"""Which input columns each output column of a canonical SELECT tells something about.

A column tells its own value. A row tells that a condition held: with `where digit =
substring(phone, 1, 1)` the harmless column `digit` spells the phone number. So every column of a
query also carries the columns in its conditions, and in the conditions of the queries it reads.

Not everything counts, or nothing useful would be left to see:
- a plain column in `group by` or `partition by` only puts rows together. An expression there labels
  them, so it counts.
- `a = b` between two plain columns is a pair. It tells nothing new when both are equally
  sensitive, which the caller decides: two tables may be joined on a confidential key.
- a count, or a test for null, of a plain column tells only that a value is there.

Only the parts of a query that are listed here are followed. Everything else is refused.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope

from harness.core.sql.parse import Canonical
from harness.errors import CheckFailedError

type Origin = tuple[str, str]  # input alias and column


@dataclass(frozen=True, slots=True)
class Flow:
    """What one column tells: about these columns, and that the columns of a pair are equal."""

    columns: frozenset[Origin] = frozenset()
    pairs: frozenset[tuple[Origin, Origin]] = frozenset()

    def __or__(self, other: Flow) -> Flow:
        """Combine two flows."""
        return Flow(self.columns | other.columns, self.pairs | other.pairs)


type Origins = dict[str, Flow]

NOTHING = Flow()
# The parts of each construct that this module reads.
FOLLOWED: dict[type[exp.Expr], frozenset[str]] = {
    exp.Select: frozenset(
        {"with_", "expressions", "distinct", "from_", "joins", "where", "group", "having"}
        | {"qualify", "order", "limit", "offset"}
    ),
    exp.SetOperation: frozenset(
        {"with_", "this", "expression", "distinct", "order", "limit", "offset"}
    ),
    exp.Table: frozenset({"this", "alias"}),
    exp.Subquery: frozenset({"this", "alias"}),
    exp.Values: frozenset({"expressions", "alias"}),
    exp.From: frozenset({"this"}),
    exp.Join: frozenset({"this", "on", "side", "kind"}),
    exp.Group: frozenset({"expressions"}),
    exp.Distinct: frozenset({"expressions"}),
    exp.Window: frozenset({"this", "partition_by", "order", "spec", "over"}),
}
SOURCES = (exp.Table, exp.Subquery, exp.Values)
RANKS = (exp.RowNumber, exp.Rank, exp.DenseRank)


def origins(text: str, inputs: Mapping[str, Sequence[str]]) -> Origins:
    """Return what each output column tells. Raise when that is not clear."""
    schema: dict[str, object] = {
        alias: dict.fromkeys(names, "text") for alias, names in inputs.items()
    }
    try:
        written = sqlglot.parse_one(text, read=Canonical)
        _check_followed(written)
        tree = qualify(
            written,
            schema=schema,
            dialect=Canonical,
            validate_qualify_columns=False,
            quote_identifiers=False,
            isolate_tables=False,
        )
        scope = build_scope(tree)
    except SqlglotError as error:
        raise CheckFailedError(f"The SQL cannot be read: {error}") from error
    if scope is None:
        raise CheckFailedError("The SQL is no SELECT.")
    reader = _Reader()
    rows = reader.rows(scope)
    return {name: flow | rows for name, flow in reader.values(scope).items()}


def _check_followed(written: exp.Expr) -> None:
    """Refuse a query with a part that nobody reads here."""
    for node in written.walk():
        for parts in (parts for kind, parts in FOLLOWED.items() if isinstance(node, kind)):
            if other := sorted(k for k, v in node.args.items() if v and k not in parts):
                raise CheckFailedError(f"`{node.key}` with `{other[0]}` is not followed.")
        if isinstance(node, exp.Table) and node.alias_column_names:
            raise CheckFailedError("A table alias with a column list is not followed.")
        if isinstance(node, exp.From | exp.Join) and not isinstance(node.this, SOURCES):
            raise CheckFailedError(f"`{node.this.key}` as a source is not followed.")
        if isinstance(node, exp.Subquery) and not isinstance(node.this, exp.Query | exp.Values):
            raise CheckFailedError("A table in parentheses is not followed.")


def _union(flows: Iterator[Flow]) -> Flow:
    found = NOTHING
    for flow in flows:
        found |= flow
    return found


class _Reader:
    def __init__(self) -> None:
        self._values: dict[int, Origins] = {}
        self._rows: dict[int, Flow] = {}

    # --- a query ---------------------------------------------------------------------------------

    def values(self, scope: Scope) -> Origins:
        """Return what the values of the columns tell, by name."""
        found = self._values.get(id(scope))
        if found is None:
            found = self._values[id(scope)] = self._read(scope)
        return found

    def rows(self, scope: Scope) -> Flow:
        """Return what it tells that a query has exactly these rows."""
        found = self._rows.get(id(scope))
        if found is None:
            found = self._rows[id(scope)] = self._read_rows(scope)
        return found

    def _read(self, scope: Scope) -> Origins:
        query = scope.expression
        if isinstance(query, exp.SetOperation):
            first, second = (self.values(part) for part in scope.set_operation_scopes)
            if len(first) != len(second):
                raise CheckFailedError("The parts of a union have different columns.")
            return {
                name: one | other
                for (name, one), other in zip(first.items(), second.values(), strict=True)
            }
        if not isinstance(query, exp.Select):
            raise CheckFailedError(f"`{query.key}` is not followed.")
        found: Origins = {}
        for item in query.expressions:
            name = item.alias_or_name
            if not name or name == "*" or name in found:
                raise CheckFailedError("A column of the SELECT has no name of its own.")
            found[name] = self._told(item, scope)
        return found

    def _read_rows(self, scope: Scope) -> Flow:
        query = scope.expression
        if isinstance(query, exp.SetOperation):
            parts = scope.set_operation_scopes
            found = _union(self.rows(part) for part in parts) | self._limits(query, scope)
            if isinstance(query, exp.Union) and not query.args.get("order"):
                if query.args.get("distinct"):
                    found |= _union(self._made(part) for part in parts)
                return found
            # Which rows stay, or their order, depends on every column.
            return found | _union(flow for part in parts for flow in self.values(part).values())
        if isinstance(query, exp.Values):
            return NOTHING
        found = _union(self._condition(part, scope) for part in _conditions(query))
        found |= self._limits(query, scope)
        if (group := query.args.get("group")) is not None:
            for item in group.expressions:
                found |= self._grouped(_meant(item, query), scope)
        if query.args.get("distinct"):
            found |= self._made(scope)
        if (order := query.args.get("order")) is not None:
            # A table keeps the order in which it was written: the place of a row is a rank.
            for item in order.expressions:
                for part in _meant(item.this, query):
                    found |= self._told(part, scope)
        for _, source in scope.selected_sources.values():
            if isinstance(source, Scope):
                found |= self.rows(source)
        return found

    def _limits(self, query: exp.Expr, scope: Scope) -> Flow:
        limits = (query.args.get(name) for name in ("limit", "offset"))
        return _union(self._told(part, scope) for part in limits if part is not None)

    def _grouped(self, items: Iterable[exp.Expr], scope: Scope) -> Flow:
        """Return what it tells that rows are put together by these values."""
        return _union(self._told(i, scope) for i in items if self._plain(i, scope) is None)

    def _made(self, scope: Scope) -> Flow:
        """Return what it tells which rows of a query are different."""
        if isinstance(scope.expression, exp.Select):
            items = [item.unalias() for item in scope.expression.expressions]
            return self._grouped(items, scope)
        return _union(iter(self.values(scope).values()))

    # --- conditions ------------------------------------------------------------------------------

    def _condition(self, node: exp.Expr, scope: Scope) -> Flow:
        """Return what it tells that a condition holds."""
        if isinstance(node, exp.And):
            return self._condition(node.this, scope) | self._condition(node.expression, scope)
        if isinstance(node, exp.Paren):
            return self._condition(node.this, scope)
        if isinstance(node, exp.EQ):
            left, right = self._plain(node.this, scope), self._plain(node.expression, scope)
            if left is not None and right is not None:
                rows = self._column_rows(node.this, scope) | self._column_rows(
                    node.expression, scope
                )
                first, second = sorted((left, right))
                return rows | Flow(pairs=frozenset({(first, second)}))
        return self._told(node, scope)

    def _plain(self, node: exp.Expr, scope: Scope) -> Origin | None:
        """Return the input column that a column hands on unchanged, if that is all it does."""
        if not isinstance(node, exp.Column):
            return None
        source = _source(node, scope)
        if isinstance(source, exp.Table):
            return (source.name, node.name)
        query = source.expression
        if not isinstance(query, exp.Select):
            return None
        for item in query.expressions:
            if item.alias_or_name == node.name:
                return self._plain(item.unalias(), source)
        return None

    # --- expressions -----------------------------------------------------------------------------

    def _told(self, node: exp.Expr, scope: Scope) -> Flow:
        """Return what the value of an expression tells."""
        if isinstance(node, exp.Count):
            return _union(self._there(part, scope) for part in node.iter_expressions())
        if isinstance(node, exp.Is) and isinstance(node.expression, exp.Null):
            return self._there(node.this, scope)
        if isinstance(node, exp.Window):
            # The order of the rows tells the value: a rank among 1, 2, 3.
            found = NOTHING if isinstance(node.this, RANKS) else self._told(node.this, scope)
            found |= self._grouped(node.args.get("partition_by") or [], scope)
            parts = (node.args.get(name) for name in ("order", "spec"))
            return found | _union(self._told(part, scope) for part in parts if part is not None)
        if isinstance(node, exp.Column):
            return self._column(node, scope)
        if isinstance(node, exp.Query) and not isinstance(node, exp.Subquery):
            for inner in scope.subquery_scopes:
                if inner.expression is node:
                    return self.rows(inner) | _union(iter(self.values(inner).values()))
            raise CheckFailedError("A subquery is not followed.")
        return _union(self._told(part, scope) for part in node.iter_expressions())

    def _there(self, node: exp.Expr, scope: Scope) -> Flow:
        """Return what it tells that an expression has a value: `nullif(x, 1)` tells `x`."""
        if isinstance(node, exp.Star | exp.Literal | exp.Null):
            return NOTHING
        if isinstance(node, exp.Paren | exp.Distinct):
            return _union(self._there(part, scope) for part in node.iter_expressions())
        if isinstance(node, exp.Column) and self._plain(node, scope) is not None:
            return self._column_rows(node, scope)
        if isinstance(node, exp.Case) and node.this is None:
            branches = node.args.get("ifs") or []
            found = _union(self._told(branch.this, scope) for branch in branches)
            results = [branch.args["true"] for branch in branches]
            if (default := node.args.get("default")) is not None:
                results.append(default)
            return found | _union(self._there(result, scope) for result in results)
        return self._told(node, scope)

    def _column(self, column: exp.Column, scope: Scope) -> Flow:
        source = _source(column, scope)
        if isinstance(source, exp.Table):
            return Flow(frozenset({(source.name, column.name)}))
        if isinstance(source.expression, exp.Values):
            return NOTHING  # rows written in the SQL
        known = self.values(source)
        if column.name not in known:
            raise CheckFailedError(f"It is not clear where `{column.sql()}` comes from.")
        return known[column.name] | self.rows(source)

    def _column_rows(self, column: exp.Expr, scope: Scope) -> Flow:
        source = _source(column, scope)
        return self.rows(source) if isinstance(source, Scope) else NOTHING


def _source(column: exp.Expr, scope: Scope) -> exp.Table | Scope:
    """Return the table or the query that a column belongs to."""
    place: Scope | None = scope
    name = column.text("table")
    while place is not None and name not in place.sources:
        place = place.parent  # a correlated subquery reads the query around it
    if place is None:
        raise CheckFailedError(f"It is not clear where `{column.sql()}` comes from.")
    source = place.sources[name]
    if isinstance(source, exp.Table | Scope):
        written = source.expression if isinstance(source, Scope) else None
        if isinstance(written, exp.Values) and written.find(exp.Column, exp.Query) is not None:
            raise CheckFailedError("`values` with a column or a subquery is not followed.")
        return source
    raise CheckFailedError(f"It is not clear where `{column.sql()}` comes from.")


def _meant(item: exp.Expr, query: exp.Expr) -> Iterator[exp.Expr]:
    """Yield what a part of `group by` or `order by` can mean: itself, a position or an alias.

    An engine may read a name as a column of the input or as an alias, so both count.
    """
    listed = query.expressions
    if isinstance(item, exp.Literal) and item.is_int:
        place = int(item.name)
        if 0 < place <= len(listed):
            yield listed[place - 1].unalias()
        return
    aliases = {part.alias.lower(): part.this for part in listed if isinstance(part, exp.Alias)}
    names = {column.name.lower() for column in item.find_all(exp.Column)}
    yield from (aliases[name] for name in sorted(names & aliases.keys()))
    if not (isinstance(item, exp.Column) and not item.table and item.name.lower() in aliases):
        yield item


def _conditions(query: exp.Expr) -> Iterator[exp.Expr]:
    """Yield the conditions that decide which rows a SELECT has."""
    for name in ("where", "having", "qualify"):
        if (part := query.args.get(name)) is not None:
            yield part.this
    for join in query.args.get("joins") or []:
        if (part := join.args.get("on")) is not None:
            yield part
