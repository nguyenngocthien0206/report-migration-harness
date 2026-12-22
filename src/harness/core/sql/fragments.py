"""Canonical SQL fragments whose column names are rewritten (the oracle filters, Q-075)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError, TokenError
from sqlglot.tokens import TokenType

from harness.core.sql.parse import Canonical
from harness.errors import ConfigError


def renamed(
    text: str, names: Mapping[str, str], columns: Sequence[str], label: str, where: str
) -> str:
    """Write one canonical expression with other column names.

    `names` maps a lower-case column name to its new name; `columns` are the names a reader
    knows, listed when the fragment names another column.
    """
    try:
        tree = sqlglot.parse_one(f"select {text}", dialect=Canonical)
    except (ParseError, TokenError) as error:
        raise ConfigError(f"{label}: `{where}` cannot be read: {error}") from error
    if not isinstance(tree, exp.Select) or len(tree.expressions) != 1 or tree.args.get("from_"):
        raise ConfigError(f"{label}: `{where}` must be one expression.")
    for column in tree.find_all(exp.Column):
        if column.table:
            raise ConfigError(f"{label}: `{where}` names a table (`{column.sql()}`).")
        if column.name.lower() not in names:
            known = ", ".join(columns)
            raise ConfigError(
                f"{label}: `{column.name}` in `{where}` is no result column of the oracle. "
                f"Known: {known}."
            )
    return _replaced(text, names)


def _replaced(text: str, names: Mapping[str, str]) -> str:
    """Replace the column names in the text as written, so a later message quotes the author.

    A name is a column unless a function call (`name(`) or a parameter (`:name`) uses it.
    """
    tokens = Canonical().tokenize(text)
    parts: list[str] = []
    done = 0
    for index, token in enumerate(tokens):
        if token.token_type not in {TokenType.VAR, TokenType.IDENTIFIER}:
            continue
        new = names.get(token.text.lower())
        after = tokens[index + 1].token_type if index + 1 < len(tokens) else None
        before = tokens[index - 1].token_type if index else None
        if new is None or after == TokenType.L_PAREN or before == TokenType.COLON:
            continue
        parts += [text[done : token.start], new]
        done = token.end + 1
    return "".join([*parts, text[done:]])
