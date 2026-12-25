"""Small helpers on canonical expressions for the code outside `harness.core.sql`."""

from __future__ import annotations

from collections.abc import Callable

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.optimizer.simplify import simplify

from harness.core.sql.parse import Canonical
from harness.errors import ConfigError


def column_names(expression: str) -> list[str]:
    """The column names of one canonical expression, in order and without repeats."""
    try:
        tree = sqlglot.parse_one(f"select {expression}", dialect=Canonical)
    except (ParseError, TokenError) as error:
        raise ConfigError(f"`{expression}` cannot be read: {error}") from error
    found: list[str] = []
    for column in tree.find_all(exp.Column):
        if column.name not in found:
            found.append(column.name)
    return found


def first_expression(select: str, dialect: str) -> str:
    """The first selected expression of a rendered SELECT, without its alias."""
    tree = sqlglot.parse_one(select, read=dialect)
    first = tree.expressions[0] if isinstance(tree, exp.Select) else tree
    value = first.this if isinstance(first, exp.Alias) else first
    return value.sql(dialect=dialect)


def template_columns(sql: str, dialect: str, template: Callable[[str], str]) -> str:
    """An expression with each column `c` replaced by `template(c)`, written as is.

    MetricFlow filters name dimensions this way: `{{ Dimension('orders__status') }}`.
    """
    tree = sqlglot.parse_one(f"select {sql}", read=dialect)

    def swap(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Column):
            return exp.Var(this=template(node.name))
        return node

    select = tree.transform(swap)
    return ", ".join(item.sql(dialect=dialect) for item in select.expressions)


def strip_catalog(sql: str, catalog: str, dialect: str) -> str:
    """A query without the database name `catalog` in front of its tables."""
    tree = sqlglot.parse_one(sql, read=dialect)
    for table in tree.find_all(exp.Table):
        if table.catalog == catalog:
            table.set("catalog", None)
    return tree.sql(dialect=dialect)


def inline_columns(expression: str, parts: dict[str, str], *, bare: bool = False) -> str:
    """A canonical expression with each column named in `parts` replaced by its expression.

    `bare` leaves out the parentheses around a column or a constant.
    """
    tree = sqlglot.parse_one(f"select {expression}", dialect=Canonical)

    def swap(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Column) and node.name in parts:
            part = sqlglot.parse_one(parts[node.name], dialect=Canonical)
            plain = isinstance(part, exp.Column | exp.Literal | exp.Boolean)
            return part if bare and plain else exp.Paren(this=part)
        return node

    select = tree.transform(swap)
    return ", ".join(item.sql(dialect=Canonical) for item in select.expressions)


def bind_canonical(expression: str, values: dict[str, object]) -> str:
    """A canonical expression with `:name` parameters replaced by literals, still canonical."""
    return ", ".join(item.sql(dialect=Canonical) for item in _bound(expression, values))


def bind_literals(expression: str, values: dict[str, object]) -> str:
    """A canonical expression with `:name` parameters replaced by literals, as generic SQL."""
    return ", ".join(item.sql() for item in _bound(expression, values))


def _bound(expression: str, values: dict[str, object]) -> list[exp.Expr]:
    try:
        tree = sqlglot.parse_one(f"select {expression}", dialect=Canonical)
    except (ParseError, TokenError) as error:
        raise ConfigError(f"`{expression}` cannot be read: {error}") from error

    def literal(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Placeholder) and node.name in values:
            value = values[node.name]
            if isinstance(value, bool):
                return exp.Boolean(this=value)
            if isinstance(value, int | float):
                return exp.Literal.number(value)
            return exp.Literal.string(str(value))
        return node

    return list(tree.transform(literal).expressions)


OPERATORS = (exp.Connector, exp.Binary, exp.Unary, exp.Case, exp.If, exp.Cast)


def always_true(expression: str) -> bool:
    """Whether a canonical condition holds for every row, such as `true or status <> 'P'`."""
    tree = simplify(sqlglot.parse_one(expression, dialect=Canonical))
    return isinstance(tree, exp.Boolean) and bool(tree.this)


def function_names(expression: str) -> list[str]:
    """The lower-case names of the functions a generic SQL expression calls, sorted."""
    tree = sqlglot.parse_one(f"select {expression}")
    names = set()
    for node in tree.find_all(exp.Func):
        if isinstance(node, OPERATORS):
            continue
        name = str(node.this) if isinstance(node, exp.Anonymous) else node.sql_name()
        names.add(name.lower())
    return sorted(names)
