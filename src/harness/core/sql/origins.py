"""Which input columns end up in each output column of a canonical SELECT.

Counts, ranks and tests for null carry no value of their arguments. Conditions of `where` and
`join` are not followed: they choose rows and are not shown.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, build_scope

from harness.core.sql.parse import Canonical
from harness.errors import CheckFailedError

type Origin = tuple[str, str]  # input alias and column
type Origins = dict[str, frozenset[Origin]]

NOTHING: frozenset[Origin] = frozenset()
# `union by name` pairs the columns by their names, not by their places.
MATCHED_BY_NAME = ("by_name", "side", "kind", "on")
RANKS = (exp.RowNumber, exp.Rank, exp.DenseRank)


def origins(text: str, inputs: Mapping[str, Sequence[str]]) -> Origins:
    """Return the input columns behind each output column. Raise when that is not clear."""
    schema: dict[str, object] = {
        alias: dict.fromkeys(names, "text") for alias, names in inputs.items()
    }
    try:
        tree = qualify(
            sqlglot.parse_one(text, read=Canonical),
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
    return _Reader().outputs(scope)


class _Reader:
    def __init__(self) -> None:
        self._known: dict[int, Origins] = {}

    def outputs(self, scope: Scope) -> Origins:
        """Return what the columns of a query carry, by name."""
        found = self._known.get(id(scope))
        if found is None:
            found = self._known[id(scope)] = self._read(scope)
        return found

    def _read(self, scope: Scope) -> Origins:
        query = scope.expression
        if isinstance(query, exp.SetOperation):
            if any(query.args.get(name) for name in MATCHED_BY_NAME):
                raise CheckFailedError("A union that matches columns by name is not followed.")
            first, second = (self.outputs(part) for part in scope.set_operation_scopes)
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
            found[name] = self._carried(item, scope)
        return found

    def _carried(self, node: exp.Expr, scope: Scope) -> frozenset[Origin]:
        if isinstance(node, exp.Count):
            return NOTHING
        if isinstance(node, exp.Window) and isinstance(node.this, RANKS):
            return NOTHING
        if isinstance(node, exp.Is) and isinstance(node.expression, exp.Null):
            return NOTHING
        if isinstance(node, exp.Column):
            return self._column(node, scope)
        if isinstance(node, exp.Query) and not isinstance(node, exp.Subquery):
            for inner in scope.subquery_scopes:
                if inner.expression is node:
                    return NOTHING.union(*self.outputs(inner).values())
            raise CheckFailedError("A subquery is not followed.")
        return NOTHING.union(*(self._carried(part, scope) for part in node.iter_expressions()))

    def _column(self, column: exp.Column, scope: Scope) -> frozenset[Origin]:
        place: Scope | None = scope
        while place is not None and column.table not in place.sources:
            place = place.parent  # a correlated subquery reads the query around it
        if place is None:
            raise CheckFailedError(f"It is not clear where `{column.sql()}` comes from.")
        source = place.sources[column.table]
        if isinstance(source, exp.Table):
            return frozenset({(source.name, column.name)})
        if isinstance(source.expression, exp.Values):
            if source.expression.find(exp.Column, exp.Query) is not None:
                raise CheckFailedError("`values` with a column or a subquery is not followed.")
            return NOTHING  # rows written in the SQL
        known = self.outputs(source)
        if column.name not in known:
            raise CheckFailedError(f"It is not clear where `{column.sql()}` comes from.")
        return known[column.name]
