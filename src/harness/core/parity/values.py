"""Values of a parity comparison: normalized text, canonical keys, numbers and tolerance."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation
from typing import Any

from harness.core.artifacts.migration import ParityMeasure

type Value = Any
type Key = tuple[Value, ...]


def normalized_text(value: Value, trim: bool, null_empty: bool, fold: bool) -> Value:
    """Trim text, turn empty text into null and fold case, as asked; other values stay."""
    if not isinstance(value, str):
        return value
    if trim:
        value = value.strip()
    if null_empty and value == "":
        return None
    return value.lower() if fold else value


def canonical(value: Value) -> Value:
    """A key value that equals across types: numbers as decimals, dates as ISO text."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, dt.date):
        return value.isoformat()
    number = number_of(value)
    if number is not None and not isinstance(value, str):
        return number.normalize()
    return value


def number_of(value: Value) -> Decimal | None:
    """A number as a decimal, or None for what is not a number."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    return None


def within(a: Value, b: Value, rule: ParityMeasure) -> bool:
    """Tell whether two measure values are equal within the tolerance of SPEC 11.1."""
    if a is None or b is None:
        return a is None and b is None
    x, y = number_of(a), number_of(b)
    if x is None or y is None:
        return bool(a == b)
    gap = abs(x - y)
    try:
        absolute = Decimal(str(rule.abs_tolerance))
        relative = Decimal(str(rule.rel_tolerance)) * max(abs(x), abs(y))
    except InvalidOperation:  # pragma: no cover - tolerances are numbers by the schema
        return gap == 0
    return gap <= absolute or gap <= relative
