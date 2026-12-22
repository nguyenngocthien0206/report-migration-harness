"""Types of the expressions of one T-SQL query, as SQL Server gives them.

The corrections need them: SQL Server divides decimals exactly and joins texts with `+`, which
the reference engine does not. Columns of tables come from the reference engine, which holds the
legacy tables (D-009); the rules of `harness.core.sql.tsql` do the rest.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence

from sqlglot import exp

from harness.core.sql.tsql.expressions import infer
from harness.core.sql.tsql.facts import Name, Output, Used
from harness.core.sql.tsql.functions import UNKNOWN, Value
from harness.core.sql.tsql.scopes import Ctes, Outputs, Reader, Scope
from harness.core.sql.tsql.types import MAX, SqlType, decimal, text_type

# Columns of a table: name, reference engine type, nullable.
type Columns = Callable[[str, str], Sequence[tuple[str, str, bool]]]
type Types = dict[int, SqlType | None]

_DECIMAL = re.compile(r"decimal\((\d+),\s*(\d+)\)")
ENGINE_TYPES = {
    "hugeint": decimal(38, 0),
    "bigint": SqlType("bigint"),
    "integer": SqlType("int"),
    "smallint": SqlType("smallint"),
    "tinyint": SqlType("tinyint"),
    "boolean": SqlType("bit"),
    "double": SqlType("float"),
    "float": SqlType("real"),
    "date": SqlType("date"),
    "timestamp": SqlType("datetime2", scale=6),
    "time": SqlType("time", scale=6),
    "varchar": text_type(MAX),
}
QUERIES = (exp.Select, exp.SetOperation, exp.Subquery)


def engine_sql_type(text: str) -> SqlType | None:
    """Return the T-SQL type of a reference engine type, or None when it has none."""
    lowered = text.strip().lower()
    match = _DECIMAL.fullmatch(lowered)
    if match:
        return decimal(int(match[1]), int(match[2]))
    return ENGINE_TYPES.get(lowered)


class EngineRelations:
    """The tables of the reference engine, for the type rules. Nothing else is known."""

    def __init__(self, columns: Columns | None) -> None:
        """`columns` describes a table by schema and name; None knows no table."""
        self._columns = columns

    def relation(self, name: Name, used: Used) -> tuple[str | None, Outputs]:
        """Return the columns of a table or view."""
        if self._columns is None or name.is_local or not name.name:
            return None, None
        found = self._columns(name.schema or "dbo", name.name)
        if not found:
            return None, None
        outputs = tuple(
            Output(column, Value(engine_sql_type(kind), nullable))
            for column, kind, nullable in found
        )
        return name.full, outputs

    def table_function(self, name: Name, used: Used) -> Outputs:
        """Table functions are not emulated, so their columns are not known."""
        return None

    def scalar_function(self, name: Name, used: Used) -> Value:
        """Functions of the legacy database are not emulated."""
        return UNKNOWN

    def variable(self, name: str) -> Value:
        """Variables are replaced by their values before the types are read."""
        return UNKNOWN


def annotate(tree: exp.Expr, columns: Columns | None) -> Types:
    """Return the type of every expression of a query by the id of its node."""
    reader = Reader(EngineRelations(columns), Used())
    found: Types = {}
    _query(reader, tree, {}, (), found)
    return found


def _query(
    reader: Reader, node: exp.Expr, ctes: Ctes, outer: Sequence[Scope], found: Types
) -> None:
    ctes = reader.common(node, ctes, outer)
    clause = node.args.get("with_")
    for cte in clause.expressions if clause is not None else ():
        _query(reader, cte.this, ctes, outer, found)
    if isinstance(node, exp.Subquery):
        _query(reader, node.this, ctes, outer, found)
    elif isinstance(node, exp.SetOperation):
        _query(reader, node.this, ctes, outer, found)
        _query(reader, node.expression, ctes, outer, found)
    elif isinstance(node, exp.Select):
        _select(reader, node, ctes, outer, found)


def _select(
    reader: Reader, node: exp.Select, ctes: Ctes, outer: Sequence[Scope], found: Types
) -> None:
    scope = reader.scope(node, ctes, outer)
    inner = (scope, *outer)
    for source in _sources(node):
        if isinstance(source, exp.Lateral):  # APPLY sees the sources on its left
            _query(reader, source.this, ctes, inner, found)
        elif isinstance(source, QUERIES):
            _query(reader, source, ctes, outer, found)
    for join in node.args.get("joins") or ():
        if join.args.get("on") is not None:
            _expressions(reader, join.args["on"], scope, ctes, found)
    for key, value in node.args.items():
        if key in ("from_", "joins", "with_", "into", "hint", "options", "for_"):
            continue
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, exp.Expr):
                _expressions(reader, child, scope, ctes, found)


def _sources(node: exp.Select) -> Iterator[exp.Expr]:
    clause = node.args.get("from_")
    if clause is not None:
        yield from _nested(clause.this)
    for join in node.args.get("joins") or ():
        yield from _nested(join.this)


def _nested(node: exp.Expr) -> Iterator[exp.Expr]:
    """A source, and the sources joined inside it, as `(a JOIN b)` holds them."""
    yield node
    for join in node.args.get("joins") or ():
        yield from _nested(join.this)


def _expressions(reader: Reader, node: exp.Expr, scope: Scope, ctes: Ctes, found: Types) -> None:
    """Type every node of one expression; a subquery in it sees this scope."""
    if isinstance(node, QUERIES):
        _query(reader, node, ctes, (scope, *scope.outer), found)
        return
    if not isinstance(node, exp.DataType | exp.Var | exp.Identifier):
        found[id(node)] = _infer(node, scope)
    for child in node.iter_expressions():
        _expressions(reader, child, scope, ctes, found)


def _infer(node: exp.Expr, scope: Scope) -> SqlType | None:
    return infer(node, scope).type
