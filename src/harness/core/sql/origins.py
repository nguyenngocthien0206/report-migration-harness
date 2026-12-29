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

A row number is another matter: engines store groups and tables in the order of their keys, so when
two rows are equal in its order, their numbers tell which key comes first. It counts as every column
behind it, unless its partition and order hold the whole key of the rows.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope

from harness.core.sql.followed import check_followed, conditions, meant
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
RANKS = (exp.Rank, exp.DenseRank)
# Window functions that give the same for two rows with the same order. All others, and every window
# with a frame of rows, also depend on the place where a row happens to be stored.
STEADY = (*RANKS, exp.Sum, exp.Count, exp.Min, exp.Max, exp.Avg)


def origins(
    text: str,
    inputs: Mapping[str, Sequence[str]],
    keys: Mapping[str, Sequence[str]] | None = None,
) -> Origins:
    """Return what each output column tells. Raise when that is not clear.

    `inputs` has the columns of each input, `keys` those that tell its rows apart, when known.
    """
    schema: dict[str, object] = {
        alias: dict.fromkeys(names, "text") for alias, names in inputs.items()
    }
    try:
        written = sqlglot.parse_one(text, read=Canonical)
        check_followed(written)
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
    reader = _Reader(inputs, keys or {})
    rows = reader.rows(scope)
    return {name: flow | rows for name, flow in reader.values(scope).items()}


def _union(flows: Iterator[Flow]) -> Flow:
    found = NOTHING
    for flow in flows:
        found |= flow
    return found


class _Reader:
    def __init__(
        self, inputs: Mapping[str, Sequence[str]], keys: Mapping[str, Sequence[str]]
    ) -> None:
        self._inputs = inputs
        self._keys = keys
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
        found = _union(self._condition(part, scope) for part in conditions(query))
        found |= self._limits(query, scope)
        if (group := query.args.get("group")) is not None:
            for item in group.expressions:
                found |= self._grouped(meant(item, query), scope)
        if query.args.get("distinct"):
            found |= self._made(scope)
        if (order := query.args.get("order")) is not None:
            # A table keeps the order in which it was written: the place of a row is a rank.
            for item in order.expressions:
                for part in meant(item.this, query):
                    found |= self._told(part, scope)
        for _, source in scope.selected_sources.values():
            if isinstance(source, Scope):
                found |= self.rows(source)
        return found

    def _limits(self, query: exp.Expr, scope: Scope) -> Flow:
        limits = [query.args[name] for name in ("limit", "offset") if query.args.get(name)]
        found = _union(self._told(part, scope) for part in limits)
        # Without an order, the first rows are those that are stored first.
        return found | self._stored(scope) if limits and not query.args.get("order") else found

    def _stored(self, scope: Scope) -> Flow:
        """Return what the order tells in which the rows of a query arrive."""
        query = scope.expression
        if isinstance(query, exp.SetOperation):
            return _union(self._left_by(part) for part in scope.set_operation_scopes)
        if (group := query.args.get("group")) is not None:
            parts = (part for item in group.expressions for part in meant(item, query))
            return _union(self._told(part, scope) for part in parts)
        found = NOTHING
        for _, source in scope.selected_sources.values():
            if isinstance(source, Scope):
                found |= self._left_by(source)
            else:
                names = self._inputs.get(source.name, ())
                found |= Flow(frozenset((source.name, name) for name in names))
        return found

    def _left_by(self, scope: Scope) -> Flow:
        """Return what the order tells in which a query leaves its rows."""
        if isinstance(scope.expression, exp.Values):
            return NOTHING
        return self._stored(scope) | self.rows(scope) | _union(iter(self.values(scope).values()))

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

    def _behind(self, node: exp.Expr, scope: Scope) -> tuple[exp.Expr, Scope]:
        """Return the expression that a column hands on unchanged, or the column of an input."""
        while isinstance(node, exp.Column):
            source = _source(node, scope)
            if isinstance(source, exp.Table) or not isinstance(source.expression, exp.Select):
                break
            items = [i for i in source.expression.expressions if i.alias_or_name == node.name]
            if not items:
                break
            node, scope = items[0].unalias(), source
        return node, scope

    def _plain(self, node: exp.Expr, scope: Scope) -> Origin | None:
        """Return the input column that a column hands on unchanged, if that is all it does."""
        found, place = self._behind(node, scope)
        if not isinstance(node, exp.Column) or not isinstance(found, exp.Column):
            return None
        source = _source(found, place)
        return (source.name, found.name) if isinstance(source, exp.Table) else None

    # --- keys ------------------------------------------------------------------------------------

    def _is_strict(self, window: exp.Window, scope: Scope) -> bool:
        """Tell whether no two rows are equal in the partition and the order of a window."""
        order = window.args.get("order")
        listed = [*(window.args.get("partition_by") or [])]
        listed += [item.this for item in order.expressions] if order is not None else []
        key = self._key(scope)
        return key is not None and key <= {_named(i) for i in listed if isinstance(i, exp.Column)}

    def _key(self, scope: Scope) -> frozenset[Origin] | None:
        """Return the columns that tell the rows apart which a SELECT reads or groups."""
        query = scope.expression
        if (group := query.args.get("group")) is not None:
            items = [part for item in group.expressions for part in meant(item, query)]
            if not items or not all(isinstance(item, exp.Column) for item in items):
                return None
            return frozenset(_named(item) for item in items)
        found: set[Origin] = set()
        for alias, (_, source) in scope.selected_sources.items():
            if isinstance(source, Scope):
                names = self._key_left_by(source)
            else:
                names = frozenset(name.lower() for name in self._keys.get(source.name, ()))
            if not names:
                return None
            found.update((alias.lower(), name) for name in names)
        return frozenset(found) or None

    def _key_left_by(self, scope: Scope) -> frozenset[str]:
        """Return the output columns that tell the rows of a query apart, none when unknown."""
        query = scope.expression
        if not isinstance(query, exp.Select):
            return frozenset()
        if query.args.get("distinct"):
            return frozenset(item.alias_or_name.lower() for item in query.expressions)
        names = {
            _named(item.unalias()): item.alias_or_name.lower()
            for item in query.expressions
            if isinstance(item.unalias(), exp.Column)
        }
        key = self._key(scope)
        if key is None or not key <= names.keys():
            return frozenset()
        return frozenset(names[column] for column in key)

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
            spec = node.args.get("spec")
            by_place = spec is not None and str(spec.args.get("kind")).upper() != "RANGE"
            by_place = by_place or not isinstance(node.this, STEADY)
            if by_place and not self._is_strict(node, scope):
                found |= self._stored(scope)
            return found | self._ordered(node, scope)
        if isinstance(node, exp.Column):
            return self._column(node, scope)
        if isinstance(node, exp.Query) and not isinstance(node, exp.Subquery):
            for inner in scope.subquery_scopes:
                if inner.expression is node:
                    return self.rows(inner) | _union(iter(self.values(inner).values()))
            raise CheckFailedError("A subquery is not followed.")
        return _union(self._told(part, scope) for part in node.iter_expressions())

    def _ordered(self, window: exp.Window, scope: Scope) -> Flow:
        """Return what the partition, the order and the frame of a window tell."""
        found = self._grouped(window.args.get("partition_by") or [], scope)
        parts = [window.args[name] for name in ("order", "spec") if window.args.get(name)]
        return found | _union(self._told(part, scope) for part in parts)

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


def _named(column: exp.Expr) -> Origin:
    """Return the source and the name of a column as it is written."""
    return column.text("table").lower(), column.name.lower()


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
