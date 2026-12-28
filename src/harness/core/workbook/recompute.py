"""Recompute a pivot from the data it reads, and compare with the values Excel saved (SPEC 6.4).

The pivot definition says which records each shown cell sums: a row item and a column item each
fix some fields, the filters hide items, a data field names the column and the aggregation.
Values are computed in Decimal and compared at 15 significant digits, the precision that Excel
keeps for a number ("Excel specifications and limits", `docs/REFERENCES.md`): a saved value that
differs in the 16th digit is the same number to Excel.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

VALUES = -2
SUPPORTED = frozenset({"sum", "count", "average", "max", "min", "countNums", "product"})

type Item = tuple[str | None, int, int, list[int]]  # type, repeated levels, data field, members


@dataclass(slots=True)
class PivotData:
    """What recompute needs of one pivot, from the reader of the workbook."""

    name: str
    sheet: str
    fields: list[str]  # cache field names, by index
    formulas: dict[str, str]  # calculated field -> formula
    items: dict[int, list[Any]]  # field -> pivot item index -> value
    hidden: dict[int, set[str]]  # field -> keys of hidden items
    rows: list[int]
    columns: list[int]
    data: list[tuple[int, str, str]]  # field, aggregation, show_as
    row_items: list[Item]
    column_items: list[Item]
    records: list[dict[str, Any]]
    cached: Callable[[int, int], Any]  # (row offset, column offset) -> saved value
    cell_name: Callable[[int, int], str]


@dataclass(slots=True)
class Mismatch:
    """A cell whose saved value differs from the recomputed one."""

    cell: str
    cached: Any
    recomputed: Any


@dataclass(slots=True)
class Result:
    """The comparison of one pivot."""

    name: str
    compared: int = 0
    mismatches: list[Mismatch] = field(default_factory=list)
    skipped: str | None = None


def key(value: Any) -> str:
    """Return a value as the text that cells and cache items share."""
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dt.date):
        return f"{value.isoformat()}T00:00:00"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return "" if value is None else str(value)


def number(value: Any) -> Decimal | None:
    """Return a saved number as the Decimal that it was written from."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, Decimal):
        return value
    return None


def _members(items: Sequence[Item]) -> list[tuple[str | None, int, list[int]]]:
    """Return each item as (type, data field, member of each level it fixes)."""
    found, previous = [], []  # type: ignore[var-annotated]
    for kind, repeated, data, members in items:
        path = [*previous[:repeated], *members]
        if kind in (None, "data"):
            previous = path
        found.append((kind, data, [] if kind == "grand" else path))
    return found


def _filters(pivot: PivotData, axis: Sequence[int], path: Sequence[int]) -> dict[str, str]:
    chosen = {}
    for field_number, member in zip(axis, path, strict=False):
        if field_number == VALUES:
            continue
        values = pivot.items.get(field_number, [])
        if member < len(values):
            chosen[pivot.fields[field_number]] = key(values[member])
    return chosen


def _data_index(axis: Sequence[int], path: Sequence[int], data: int) -> int:
    if VALUES in axis and axis.index(VALUES) < len(path):
        return path[axis.index(VALUES)]
    return data


@dataclass(frozen=True, slots=True)
class Shown:
    """A shown value of a pivot: the keys it stands for, its field, and how it was reached.

    A total has no key for the fields that it adds up over.
    """

    keys: dict[str, str]
    field: str
    cell: str
    saved: Any
    computed: Decimal | None


def recompute(pivot: PivotData) -> Result:
    """Compare every shown value of the pivot with the one computed from its records."""
    result = Result(pivot.name)
    for _, aggregation, show_as in pivot.data:
        if aggregation not in SUPPORTED or show_as != "normal":
            result.skipped = f"`{aggregation}` shown as `{show_as}` is not recomputed"
            return result
    for item in shown_values(pivot):
        result.compared += 1
        if not _equal(item.computed, item.saved):
            result.mismatches.append(Mismatch(item.cell, item.saved, _plain(item.computed)))
    return result


def shown_values(pivot: PivotData) -> Iterator[Shown]:
    """Yield every value cell of the pivot, with the value computed from its records."""
    hidden = {pivot.fields[f]: keys for f, keys in pivot.hidden.items() if keys}
    records = [
        record
        for record in pivot.records
        if not any(key(record.get(name)) in keys for name, keys in hidden.items())
    ]
    rows = _members(pivot.row_items) or [(None, 0, [])]
    columns = _members(pivot.column_items) or [(None, 0, [])]
    for down, (_, row_data, row_path) in enumerate(rows):
        fixed = _filters(pivot, pivot.rows, row_path)
        for across, (_, column_data, column_path) in enumerate(columns):
            chosen = {**fixed, **_filters(pivot, pivot.columns, column_path)}
            data = _data_index(pivot.columns, column_path, column_data)
            if VALUES in pivot.rows:
                data = _data_index(pivot.rows, row_path, row_data)
            if data >= len(pivot.data):
                continue
            kept = [r for r in records if all(key(r.get(n)) == v for n, v in chosen.items())]
            yield Shown(
                keys=chosen,
                field=pivot.fields[pivot.data[data][0]],
                cell=pivot.cell_name(down, across),
                saved=pivot.cached(down, across),
                computed=_value(pivot, data, kept),
            )


def _plain(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


PRECISION = 15


def significant(value: Decimal) -> Decimal:
    """Return the value rounded to the 15 significant digits that Excel keeps."""
    if value == 0:
        return Decimal(0)
    return value.quantize(Decimal(1).scaleb(value.adjusted() - PRECISION + 1)).normalize()


def _equal(computed: Decimal | None, cached: Any) -> bool:
    if computed is None:
        return cached is None or cached == ""
    saved = number(cached)
    return saved is not None and significant(computed) == significant(saved)


def _value(pivot: PivotData, data: int, records: Sequence[Mapping[str, Any]]) -> Decimal | None:
    field_number, aggregation, _ = pivot.data[data]
    name = pivot.fields[field_number]
    if name in pivot.formulas:
        sums = {
            column: sum((number(r.get(column)) or Decimal(0) for r in records), Decimal(0))
            for column in pivot.fields
            if column not in pivot.formulas
        }
        return evaluate(pivot.formulas[name], sums) if records else None
    values = [r.get(name) for r in records]
    if aggregation == "count":
        found = sum(1 for value in values if value is not None and value != "")
        return Decimal(found) if records else None
    numbers = [n for n in map(number, values) if n is not None]
    if aggregation == "countNums":
        return Decimal(len(numbers)) if records else None
    if not numbers:
        return None
    if aggregation == "sum":
        return sum(numbers, Decimal(0))
    if aggregation == "average":
        return sum(numbers, Decimal(0)) / len(numbers)
    if aggregation == "max":
        return max(numbers)
    if aggregation == "min":
        return min(numbers)
    product = Decimal(1)
    for value in numbers:
        product *= value
    return product


_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|'((?:[^']|'')+)'|([A-Za-z_][\w.]*)|(.))")


def evaluate(formula: str, sums: Mapping[str, Decimal]) -> Decimal | None:
    """Evaluate a calculated field: field names stand for their sums. Only + - * / ^ ( )."""
    tokens: list[tuple[str, Any]] = []
    for found in _TOKEN.finditer(formula.lstrip("=")):
        digits, quoted, word, other = found.groups()
        if digits:
            tokens.append(("n", Decimal(digits)))
        elif quoted or word:
            tokens.append(("n", sums.get((quoted or word).replace("''", "'"), Decimal(0))))
        elif other and other.strip():
            tokens.append(("o", other))
    try:
        value, rest = _sum(tokens)
    # Decimal errors (overflow, division by zero) are ArithmeticError; deep nesting recurses.
    except (ArithmeticError, IndexError, ValueError, RecursionError):
        return None
    return value if not rest else None


def _sum(tokens: list[tuple[str, Any]]) -> tuple[Decimal, list[tuple[str, Any]]]:
    value, tokens = _product(tokens)
    while tokens and tokens[0] in (("o", "+"), ("o", "-")):
        sign = tokens[0][1]
        right, tokens = _product(tokens[1:])
        value = value + right if sign == "+" else value - right
    return value, tokens


def _product(tokens: list[tuple[str, Any]]) -> tuple[Decimal, list[tuple[str, Any]]]:
    value, tokens = _power(tokens)
    while tokens and tokens[0] in (("o", "*"), ("o", "/")):
        sign = tokens[0][1]
        right, tokens = _power(tokens[1:])
        if sign == "/" and right == 0:
            raise ZeroDivisionError
        value = value * right if sign == "*" else value / right
    return value, tokens


def _power(tokens: list[tuple[str, Any]]) -> tuple[Decimal, list[tuple[str, Any]]]:
    value, tokens = _atom(tokens)
    if tokens and tokens[0] == ("o", "^"):
        right, tokens = _power(tokens[1:])
        value = value**right
    return value, tokens


def _atom(tokens: list[tuple[str, Any]]) -> tuple[Decimal, list[tuple[str, Any]]]:
    kind, value = tokens[0]
    if kind == "n":
        return value, tokens[1:]
    if value == "-":
        inner, rest = _atom(tokens[1:])
        return -inner, rest
    if value == "(":
        inner, rest = _sum(tokens[1:])
        if not rest or rest[0] != ("o", ")"):
            raise ValueError("unclosed parenthesis")
        return inner, rest[1:]
    raise ValueError(f"unexpected {value}")
