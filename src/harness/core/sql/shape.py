"""The shape of a simple dataset: columns, sums and one condition over one relation.

A semantic tool has its own query builder, so it cannot take a SELECT as it is. It can take columns,
aggregations and a condition. A query with more in it has no shape.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import sqlglot
from sqlglot import exp

ADDED_UP: dict[type[exp.Expr], str] = {exp.Sum: "sum", exp.Min: "min", exp.Max: "max"}
PLAIN = {"kind", "expressions", "from_", "from", "where", "group", "order", "distinct"}


@dataclass(frozen=True, slots=True)
class Field:
    """A selected column: the column it reads, and how rows of it are made one."""

    column: str
    aggregation: str | None = None


@dataclass(frozen=True, slots=True)
class Shape:
    """A dataset without its SELECT. `condition` reads its columns as `<table>.<column>`."""

    fields: Mapping[str, Field]
    condition: str | None
    order: tuple[tuple[str, bool], ...]  # the column and whether it runs down
    grouped: bool


def shape_of(sql: str, dialect: str, table: str) -> Shape | None:
    """Return the shape of rendered SQL, or None when the query does more than a shape says."""
    tree = sqlglot.parse_one(sql, dialect=dialect)
    if not isinstance(tree, exp.Select) or any(
        value for name, value in tree.args.items() if name not in PLAIN
    ):
        return None
    distinct = tree.args.get("distinct")
    if distinct is not None and distinct.args.get("on"):
        return None
    if tree.find(exp.Subquery, exp.Join, exp.Window) or len(list(tree.find_all(exp.Table))) != 1:
        return None
    fields = {}
    for item in tree.selects:
        found = _field(item.unalias())
        if found is None:
            return None
        fields[item.alias_or_name] = found
    group = tree.args.get("group")
    keys = {item.name for item in group.expressions} if group else set()
    plain = {item.column for item in fields.values() if item.aggregation is None}
    adds_up = len(plain) < len(fields)
    if (group or adds_up) and keys != plain:
        return None
    where = tree.args.get("where")
    renamed = {name for name, item in fields.items() if item.column != name}
    if where is not None and any(c.name in renamed for c in where.find_all(exp.Column)):
        return None  # one engine reads the new name there, another one the column
    order = _order(tree.args.get("order"), fields)
    if order is None:
        return None
    return Shape(
        fields,
        None if where is None else _condition(where.this, dialect, table),
        order,
        bool(group or adds_up or distinct),
    )


def _field(item: exp.Expr) -> Field | None:
    if isinstance(item, exp.Column):
        return None if isinstance(item.this, exp.Star) else Field(item.name)
    if type(item) in ADDED_UP and isinstance(item.this, exp.Column):
        return Field(item.this.name, ADDED_UP[type(item)])
    return None


def _order(
    order: exp.Expr | None, fields: Mapping[str, Field]
) -> tuple[tuple[str, bool], ...] | None:
    """Return the order under the new names, or None when it reads something that is not shown."""
    by_column = {item.column: name for name, item in fields.items() if item.aggregation is None}
    found: dict[str, bool] = {}
    for item in order.expressions if order else []:
        if not isinstance(item.this, exp.Column):
            return None
        name = item.this.name if item.this.name in fields else by_column.get(item.this.name)
        if name is None:
            return None
        found.setdefault(name, bool(item.args.get("desc")))
    return tuple(found.items())


def _condition(tree: exp.Expr, dialect: str, table: str) -> str:
    found = tree.unnest().copy()
    for column in list(found.find_all(exp.Column)):
        column.set("table", exp.to_identifier("shape_table"))
    return found.sql(dialect=dialect).replace("shape_table.", f"{table}.")
