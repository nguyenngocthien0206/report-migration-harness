"""Result tables and the arithmetic of SQL Server."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any

from estate.catalog import Case

type Off = Collection[str]


@dataclass(frozen=True, slots=True)
class Table:
    """Columns and rows of one result."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]

    def dicts(self) -> list[dict[str, Any]]:
        """Return each row by column name."""
        return [dict(zip(self.columns, row, strict=True)) for row in self.rows]


def sort_key(row: Iterable[Any]) -> tuple[Any, ...]:
    """Sort by all columns, nulls first."""
    return tuple((value is not None, value) if value is not None else (False,) for value in row)


def view(columns: tuple[str, ...], rows: Iterable[tuple[Any, ...]], case: Case) -> Table:
    """Keep the rows of a case. A view has no order, so sort by every column."""
    found = list(rows)
    if case.rows:
        at = columns.index(case.rows.column)
        low: Any = case.rows.low
        high: Any = case.rows.high
        found = [row for row in found if low <= row[at] <= high]
    return Table(columns, tuple(sorted(found, key=sort_key)))


def money(value: Decimal, places: int = 2) -> Decimal:
    """Round half away from zero, as `CAST` to a decimal type and Excel `ROUND` do."""
    return value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def divide(left: Decimal, right: Decimal, scale: int = 6) -> Decimal:
    """Divide as SQL Server does: digits after the scale of the result are cut, not rounded."""
    return (left / right).quantize(Decimal(1).scaleb(-scale), ROUND_DOWN)


def ratio(left: Decimal | int, right: Decimal | int, places: int = 4) -> Decimal | None:
    """Divide and round, or return None without a denominator."""
    return money(Decimal(left) / Decimal(right), places) if right else None
