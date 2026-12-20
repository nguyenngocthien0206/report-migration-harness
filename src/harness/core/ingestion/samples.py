"""Guesses the columns of files and API answers from their values. A person confirms them."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from harness.interfaces import ColumnInfo

# A code such as `001` is no number: its zeros would be lost.
INTEGER = re.compile(r"-?(0|[1-9]\d{0,17})")
NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?")
DATE = re.compile(r"\d{4}-\d\d-\d\d")
MOMENT = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d.*")


def columns_of(records: Iterable[Mapping[str, Any]], *, texts: bool) -> list[ColumnInfo]:
    """Return every field with the type that all its values fit, and whether one was empty.

    `texts`: the format knows only texts, as CSV does. A text of JSON that looks like a number is
    a text, because JSON could have written a number.
    """
    values: dict[str, list[Any]] = {}
    count = 0
    for record in records:
        count += 1
        for name, value in record.items():
            found = values.setdefault(name, [])
            if value is not None:
                found.append(value)
    return [
        ColumnInfo(name, _type_of(found, texts=texts), len(found) < count)
        for name, found in values.items()
    ]


def _type_of(values: Sequence[Any], *, texts: bool) -> str:
    kinds = {type(value) for value in values}
    if not kinds:
        return "varchar"
    if kinds == {bool}:
        return "boolean"
    if kinds == {int}:
        return "bigint"
    if kinds <= {int, float, Decimal}:
        return f"decimal(38,{max(_decimals(value) for value in values)})"
    if kinds != {str}:
        return "json"  # an object, a list, or a mix
    if texts and {value.lower() for value in values} <= {"true", "false"}:
        return "boolean"
    if texts and all(INTEGER.fullmatch(value) for value in values):
        return "bigint"
    if texts and all(NUMBER.fullmatch(value) for value in values):
        return f"decimal(38,{max(_decimals(Decimal(value)) for value in values)})"
    if all(DATE.fullmatch(value) and _moment(value) for value in values):
        return "date"
    if all(MOMENT.fullmatch(value) and _moment(value) for value in values):
        zoned = all(dt.datetime.fromisoformat(value).tzinfo for value in values)
        return "timestamp with time zone" if zoned else "timestamp"
    return "varchar"


def _decimals(value: Any) -> int:
    exponent = Decimal(repr(value) if isinstance(value, float) else value).as_tuple().exponent
    return max(-exponent, 0) if isinstance(exponent, int) else 0


def _moment(value: str) -> bool:
    try:
        dt.datetime.fromisoformat(value)
    except ValueError:
        return False
    return True
