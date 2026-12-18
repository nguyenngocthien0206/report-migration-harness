"""Read canonical SQL (SPEC 7.1). The parser renames some vendor functions, so tokens are kept."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import ClassVar

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import ParseError, TokenError
from sqlglot.parser import Parser as BaseParser
from sqlglot.tokens import Token, TokenType

from harness.core.sql.functions import BUILDERS
from harness.errors import CheckFailedError

# Kept as written: the harness translates them, with their arguments in canonical order.
KEPT = frozenset({*BUILDERS, "round_half_even"})


def _kept(name: str) -> Callable[[list[exp.Expr]], exp.Expr]:
    def build(args: list[exp.Expr]) -> exp.Expr:
        return exp.Anonymous(this=name, expressions=args)

    return build


class Canonical(Dialect):
    """The default dialect, except that harness functions stay calls of their own name."""

    class Parser(BaseParser):
        """Reads harness functions as plain calls."""

        FUNCTIONS: ClassVar[dict[str, Callable[..., exp.Expr]]] = {
            **BaseParser.FUNCTIONS,
            **{name.upper(): _kept(name) for name in KEPT},
        }


# Words that may stand before `(` without calling a function. `cube`, `rollup` and
# `grouping sets` are here so that they are not reported as unknown functions; the syntax
# allowlist refuses them.
SYNTAX = frozenset(
    {
        TokenType.ALIAS,
        TokenType.ALL,
        TokenType.AND,
        TokenType.ANY,
        TokenType.BETWEEN,
        TokenType.CASE,
        TokenType.COMMA,
        TokenType.CUBE,
        TokenType.DISTINCT,
        TokenType.ELSE,
        TokenType.EXCEPT,
        TokenType.EXISTS,
        TokenType.FILTER,
        TokenType.FROM,
        TokenType.GROUP_BY,
        TokenType.GROUPING_SETS,
        TokenType.HAVING,
        TokenType.IN,
        TokenType.INTERSECT,
        TokenType.IS,
        TokenType.JOIN,
        TokenType.L_PAREN,
        TokenType.LIKE,
        TokenType.NOT,
        TokenType.ON,
        TokenType.OR,
        TokenType.ORDER_BY,
        TokenType.OVER,
        TokenType.PARTITION_BY,
        TokenType.ROLLUP,
        TokenType.SELECT,
        TokenType.SOME,
        TokenType.THEN,
        TokenType.UNION,
        TokenType.USING,
        TokenType.VALUES,
        TokenType.WHEN,
        TokenType.WHERE,
        TokenType.WITH,
    }
)
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
# Words of a type name that the tokenizer reads as plain words, as in `timestamp with time zone`.
TYPE_WORDS = frozenset({"with", "without", "time", "zone", "local"})


@dataclass(frozen=True, slots=True)
class Call:
    """A function call as written: its name in lower case and its line."""

    name: str
    line: int


@dataclass(frozen=True, slots=True)
class CastType:
    """The type of a `cast` as written, with its line."""

    name: str
    line: int


@dataclass(frozen=True, slots=True)
class Parsed:
    """Canonical SQL with its tokens and its statements."""

    text: str
    tokens: tuple[Token, ...]
    statements: tuple[exp.Expr, ...]


def parse(text: str) -> Parsed:
    """Tokenize and parse. Raise `CheckFailedError` with the line when the SQL cannot be read."""
    try:
        tokens = tuple(sqlglot.tokenize(text, read=Canonical))
        statements = tuple(item for item in sqlglot.parse(text, read=Canonical) if item is not None)
    except TokenError as error:
        raise CheckFailedError(f"The SQL cannot be read: {error}") from error
    except ParseError as error:
        detail = error.errors[0] if error.errors else {}
        line = detail.get("line")
        where = f" (line {line})" if line else ""
        message = detail.get("description") or str(error)
        raise CheckFailedError(f"The SQL cannot be read{where}: {message}") from error
    return Parsed(text, tokens, statements)


def calls(tokens: tuple[Token, ...]) -> Iterator[Call]:
    """Yield every name written right before `(`, except SQL syntax and `cast`.

    A name right after `as` is a type (`as number(18, 2)`) or an alias with columns (`as t(x)`);
    a name whose parenthesis is followed by `as (` is a CTE with columns (`with t(a) as (...)`).
    """
    for index, token in enumerate(tokens[:-1]):
        before = tokens[index - 1] if index else None
        if (
            tokens[index + 1].token_type == TokenType.L_PAREN
            and (before is None or before.token_type != TokenType.ALIAS)
            and token.token_type not in SYNTAX
            and WORD.match(token.text)
            and token.text.lower() != "cast"
            and not _named_columns(tokens, index + 1)
        ):
            yield Call(token.text.lower(), token.line)


def _named_columns(tokens: tuple[Token, ...], start: int) -> bool:
    """Tell whether the parenthesis at `start` closes right before `as (`."""
    depth = 0
    for index in range(start, len(tokens)):
        kind = tokens[index].token_type
        depth += (kind == TokenType.L_PAREN) - (kind == TokenType.R_PAREN)
        if depth == 0:
            kinds = [item.token_type for item in tokens[index + 1 : index + 3]]
            return kinds == [TokenType.ALIAS, TokenType.L_PAREN]
    return False


def cast_types(tokens: tuple[Token, ...]) -> Iterator[CastType]:
    """Yield the whole type of every `cast(... as type)` as written, such as `number(18,2)`."""
    for index, token in enumerate(tokens[:-1]):
        if token.text.lower() != "cast" or tokens[index + 1].token_type != TokenType.L_PAREN:
            continue
        depth, written, line = 0, list[str](), token.line
        for current in tokens[index + 1 :]:
            depth += (current.token_type == TokenType.L_PAREN) - (
                current.token_type == TokenType.R_PAREN
            )
            if depth == 0:
                break
            if written:
                written.append(current.text.lower())
            elif depth == 1 and current.token_type == TokenType.ALIAS:
                written.append("")
                line = current.line
        if written:
            text = " ".join(written[1:])
            yield CastType(re.sub(r"\s*([(),])\s*", r"\1", text), line)


def typed_literals(tokens: tuple[Token, ...]) -> Iterator[CastType]:
    """Yield the type of every typed literal such as `date '2026-01-01'`, as written."""
    for index, token in enumerate(tokens):
        if token.token_type != TokenType.STRING:
            continue
        start = index
        while start > 0 and (
            tokens[start - 1].token_type in BaseParser.TYPE_TOKENS
            or tokens[start - 1].text.lower() in TYPE_WORDS
        ):
            start -= 1
        # `x at time zone 'UTC'` is no literal; the syntax check reports it.
        if start < index and not (start > 0 and tokens[start - 1].text.lower() == "at"):
            written = " ".join(item.text.lower() for item in tokens[start:index])
            yield CastType(written, tokens[start].line)


def line_of(node: exp.Expr) -> int | None:
    """Return the line of a node, from the first identifier below it that has one."""
    for item in [node, *node.find_all(exp.Identifier)]:
        line = item.meta.get("line") if isinstance(item, exp.Identifier) else None
        if isinstance(line, int):
            return line
    return None
