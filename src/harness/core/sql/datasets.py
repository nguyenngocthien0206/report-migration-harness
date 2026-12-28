"""Canonical SQL of report datasets: its output columns, a stable order and a filter around it."""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError

from harness.core.sql.parse import Canonical, parse
from harness.errors import CheckFailedError


def _query(text: str) -> exp.Query:
    parsed = parse(text)
    if len(parsed.statements) != 1 or not isinstance(parsed.statements[0], exp.Query):
        raise CheckFailedError("A dataset is one SELECT.")
    return parsed.statements[0].copy()


def output_names(text: str) -> list[str]:
    """Return the names of the selected columns, in order. Every one needs a name of its own."""
    names = [item.alias_or_name for item in _query(text).selects]
    if "" in names or "*" in names:
        raise CheckFailedError("Name every selected column of a dataset, without `*`.")
    if doubled := sorted({name for name in names if names.count(name) > 1}):
        raise CheckFailedError(f"The dataset selects `{doubled[0]}` twice.")
    return names


def read_columns(text: str) -> set[str]:
    """Return every column name that the query reads."""
    return {column.name for column in _query(text).find_all(exp.Column)}


def showing(text: str, columns: set[str]) -> set[str]:
    """Return the output names that show a value of one of the columns. A count shows none."""
    return {
        item.alias_or_name
        for item in _query(text).selects
        for column in item.find_all(exp.Column)
        if column.name in columns and column.find_ancestor(exp.Count) is None
    }


def in_order(text: str) -> str:
    """Return the query with its order completed by every selected column.

    A query without a full order may give its rows in another order next time, and the same report
    would then be another file.
    """
    tree = _query(text)
    order = tree.args.get("order")
    given = list(order.expressions) if order else []
    taken = {
        item.this.name
        for item in given
        if isinstance(item, exp.Ordered) and isinstance(item.this, exp.Column)
    }
    more = [exp.Ordered(this=exp.column(n)) for n in output_names(text) if n not in taken]
    tree.set("order", exp.Order(expressions=[*given, *more]))
    return tree.sql(dialect=Canonical, pretty=True)


def filtered(text: str, conditions: list[str]) -> str:
    """Return the rows of the query that meet every condition on its output columns."""
    if not conditions:
        return text
    tree = _query(text)
    selected = output_names(text)
    names = [exp.column(name) for name in selected]
    outer = exp.select(*names).from_(tree.subquery("data"))
    for condition in conditions:
        outer = outer.where(exp.paren(_condition(condition, selected)))
    return outer.sql(dialect=Canonical, pretty=True)


def _condition(text: str, selected: list[str]) -> exp.Expr:
    """Read one condition by itself, so that it cannot reach around the others."""
    try:
        parts = sqlglot.parse(text, dialect=Canonical)
    except (ParseError, TokenError) as error:
        raise CheckFailedError(f"The filter `{text}` cannot be read.") from error
    found = parts[0] if len(parts) == 1 else None
    if found is None or found.find(exp.Query):
        raise CheckFailedError(f"The filter `{text}` is not one condition on the dataset.")
    for column in found.find_all(exp.Column):
        if column.name not in selected:
            raise CheckFailedError(
                f"The filter `{text}` reads `{column.name}`, which the dataset does not select."
            )
    return found
