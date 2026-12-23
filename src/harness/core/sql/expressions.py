"""Small helpers on canonical expressions for the code outside `harness.core.sql`."""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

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
