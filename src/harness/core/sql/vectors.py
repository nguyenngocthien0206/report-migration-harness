"""Test vectors of the function catalog as canonical SQL queries (SPEC 7.2, 7.3).

Values are JSON. Typed values carry their logical type: `{date: "2026-02-28"}`,
`{timestamp: "2026-01-31T18:30:00Z"}` (UTC, stored without time zone) or `{number: "1.005"}`
(a decimal with exactly those digits). A plain string is text, a plain number a literal.

- scalar: `select f(a, b) as result`
- aggregate: `in: [[x1, x2, ...], b, ...]` gives `select f(x, b) as result from (values ...)`
- window: the same rows, `f() over (order by x)` when the vector gives only rows, else
  `f(x, b) over (order by x)`; one result per row, in the order written
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from pydantic import JsonValue

from harness.core.artifacts.platform import CanonicalFunction, Vector
from harness.errors import CheckFailedError


def vector_sql(function: CanonicalFunction, vector: Vector) -> str:
    """Return the canonical SQL that computes one vector of a function."""
    if function.kind == "scalar":
        return f"select {_call(function, [literal(value) for value in vector.in_])} as result"
    rows, *rest = vector.in_ or [None]
    if not isinstance(rows, list):
        raise CheckFailedError(f"`{function.name}`: the first input of a vector lists the rows.")
    args = [literal(value) for value in rest]
    if function.kind == "aggregate":
        values = ", ".join(f"({literal(value)})" for value in rows)
        call = _call(function, ["x", *args])
        return f"select {call} as result from (values {values}) as t(x)"  # noqa: S608 - quoted
    # Ranking functions read no column; the others (`lag(x, 1)`) take x before their arguments.
    call = _call(function, ["x", *args] if args else [])
    values = ", ".join(f"({number}, {literal(value)})" for number, value in enumerate(rows, 1))
    source = f"from (values {values}) as t(n, x)"
    return f"select {call} over (order by x) as result {source} order by n"


def literal(value: JsonValue) -> str:
    """Write one vector value as a canonical SQL literal."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    if isinstance(value, str):
        return _quote(value)
    if isinstance(value, dict) and len(value) == 1:
        ((kind, text),) = value.items()
        if isinstance(text, str):
            if kind == "date":
                return f"cast({_quote(text)} as date)"
            if kind == "timestamp":
                wall = text.removesuffix("Z").replace("T", " ")
                return f"cast({_quote(wall)} as timestamp)"
            if kind == "number":
                return f"cast({_quote(text)} as number{_precision(text)})"
    raise CheckFailedError(f"{value!r} is not a vector value (SPEC 7.2).")


def _call(function: CanonicalFunction, args: Sequence[str]) -> str:
    return f"{function.name}({', '.join(args)})"


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _precision(text: str) -> str:
    try:
        number = Decimal(text)
    except InvalidOperation as error:
        raise CheckFailedError(f"`{text}` is not a decimal number.") from error
    _, digits, exponent = number.as_tuple()
    if not isinstance(exponent, int):
        raise CheckFailedError(f"`{text}` is not a finite number.")
    scale = max(-exponent, 0)
    precision = max(len(digits) + max(exponent, 0), scale, 1)
    return f"({precision}, {scale})"
