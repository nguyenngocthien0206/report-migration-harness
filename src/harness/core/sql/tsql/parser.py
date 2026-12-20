"""Tokens and trees of T-SQL. Function calls keep their name, because typing needs it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import ClassVar

from sqlglot import exp
from sqlglot.dialects.tsql import TSQL
from sqlglot.errors import ParseError, TokenError
from sqlglot.parsers.tsql import TSQLParser
from sqlglot.tokens import Token, TokenType

# Functions whose arguments are not a plain list, for example `CAST(x AS int)`.
KEYWORD_ARGUMENTS = frozenset(
    {"CAST", "CONVERT", "OPENJSON", "STRING_AGG", "TRIM", "TRY_CAST", "TRY_CONVERT"}
)


class Legacy(TSQL):
    """T-SQL as it was written: no command swallows the text after it, no function is renamed."""

    class Tokenizer(TSQL.Tokenizer):
        """Gives every word its own token, also after `FETCH` or `GO`."""

        COMMANDS: ClassVar[set[TokenType]] = set()
        # The parser reads `real` as `float` and `text` as `varchar(max)`. Without a keyword they
        # stay names, which `types` knows.
        KEYWORDS: ClassVar[dict[str, TokenType]] = {
            name: kind
            for name, kind in TSQL.Tokenizer.KEYWORDS.items()
            if name not in ("REAL", "TEXT", "NTEXT")
        }

    class Parser(TSQLParser):
        """Reads functions as plain calls. `CAST` and `CONVERT` stay casts."""

        FUNCTIONS: ClassVar[dict[str, Callable[..., exp.Expr]]] = {}
        FUNCTION_PARSERS: ClassVar[dict[str, Callable[..., exp.Expr]]] = {
            name: parser
            for name, parser in TSQLParser.FUNCTION_PARSERS.items()
            if name in KEYWORD_ARGUMENTS
        }


QUOTED = frozenset(
    {TokenType.IDENTIFIER, TokenType.STRING, TokenType.NATIONAL_STRING, TokenType.HEX_STRING}
)


def word(token: Token | None) -> str:
    """Return the first word of a token in upper case, or nothing for quoted text."""
    if token is None or token.token_type in QUOTED:
        return ""
    return token.text.upper().split(" ", 1)[0]


def tokenize(text: str) -> list[Token] | None:
    """Return the tokens, or None when a quote or comment never ends."""
    try:
        return Legacy().tokenize(text)
    except TokenError:
        return None


def text_of(tokens: Sequence[Token], text: str) -> str:
    """Return the source text that a run of tokens covers."""
    return text[tokens[0].start : tokens[-1].end + 1] if tokens else ""


def step(token: Token) -> int:
    """Return how a token changes the depth of parentheses."""
    return {TokenType.L_PAREN: 1, TokenType.R_PAREN: -1}.get(token.token_type, 0)


def closing(tokens: Sequence[Token], position: int) -> int:
    """Return the position of the parenthesis that closes the one at a position."""
    depth = 0
    for index in range(position, len(tokens)):
        depth += step(tokens[index])
        if depth == 0:
            return index
    return len(tokens) - 1


def plain_text(tokens: Sequence[Token], source: str) -> str:
    """Return the source of some tokens, rewritten where the parser does not know the form.

    `a += 1` becomes `a = 1`, and `OPENDATASOURCE('provider', 'address').db.dbo.t` becomes a name
    of four parts.
    """
    if not tokens:
        return ""
    text, start = text_of(tokens, source), tokens[0].start
    changes: list[tuple[int, int, str]] = []
    for index, (token, following) in enumerate(pairwise(tokens)):
        joined = token.end + 1 == following.start and following.token_type is TokenType.EQ
        if joined and token.text in ("+", "-", "*", "/", "%", "&", "|", "^"):
            changes.append((token.start, token.start, " "))
        elif is_data_source(tokens, index):
            changes.append(
                (token.start, tokens[closing(tokens, index + 1)].end, "[OPENDATASOURCE]")
            )
    for first, last, new in reversed(changes):
        text = f"{text[: first - start]}{new}{text[last - start + 1 :]}"
    return text


def is_data_source(tokens: Sequence[Token], index: int) -> bool:
    """Tell whether `OPENDATASOURCE(...)` starts here. A table name follows it."""
    return (
        word(tokens[index]) == "OPENDATASOURCE"
        and index + 1 < len(tokens)
        and tokens[index + 1].token_type is TokenType.L_PAREN
    )


def find_word(tokens: Sequence[Token], words: Sequence[str], start: int = 0) -> int:
    """Return where one of the words stands outside parentheses, or the end of the list."""
    depth = 0
    for index in range(start, len(tokens)):
        depth += step(tokens[index])
        if depth == 0 and word(tokens[index]) in words:
            return index
    return len(tokens)


def split_commas(tokens: Sequence[Token]) -> list[list[Token]]:
    """Split a list at the commas outside parentheses."""
    found: list[list[Token]] = [[]]
    depth = 0
    for token in tokens:
        depth += step(token)
        if token.token_type is TokenType.COMMA and depth == 0:
            found.append([])
        else:
            found[-1].append(token)
    return [item for item in found if item]


def open_quote(text: str) -> int | None:
    """Return where a quote or comment starts that never ends."""
    ends = {"'": "'", '"': '"', "[": "]"}
    position, size = 0, len(text)
    while position < size:
        start, two = position, text[position : position + 2]
        if two == "--":
            position = text.find("\n", position)
            if position < 0:
                return None
        elif two == "/*":
            depth = 1
            position += 2
            while depth:
                opened, closed = text.find("/*", position), text.find("*/", position)
                if closed < 0:
                    return start
                inner = 0 <= opened < closed
                depth += 1 if inner else -1
                position = (opened if inner else closed) + 2
        elif text[position] in ends:
            # A doubled quote closes and opens again, which gives the same end.
            position = text.find(ends[text[position]], position + 1) + 1
            if position == 0:
                return start
        else:
            position += 1
    return None


def parse(text: str) -> exp.Expr | None:
    """Return the tree of one query or DML statement, or None when it cannot be read."""
    try:
        trees = Legacy().parse(text)
    except (ParseError, TokenError, RecursionError):
        return None
    if len(trees) != 1 or trees[0] is None or trees[0].find(exp.Command):
        return None
    return trees[0]
