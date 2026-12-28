"""Finds a number in rendered workbooks by the keys next to it, whatever the layout is."""

from __future__ import annotations

import csv
import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

type Grid = Sequence[Sequence[Any]]

EXACT = 1e-15  # Excel keeps 15 significant digits


def golden(root: Path, migration: str, case: str) -> list[dict[str, str]]:
    """What people saw: `tests/golden/legacy/<ID>/<case>.report.csv`."""
    path = root / "tests" / "golden" / "legacy" / migration / f"{case}.report.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows
    return rows


def sheets_of(files: Iterable[Path]) -> Sheets:
    """The saved values of every sheet of some workbooks."""
    found = [
        [list(row) for row in sheet.values]
        for path in files
        for sheet in load_workbook(path, data_only=True).worksheets
    ]
    assert found, "no workbook was written"
    return Sheets(found)


def text_of(value: Any) -> str:
    """A key as the golden files write it."""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    return value.isoformat() if isinstance(value, dt.date) else str(value)


class Sheets:
    """The values of some sheets."""

    def __init__(self, grids: Sequence[Grid]) -> None:
        self.grids = grids
        self._rows: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for number, grid in enumerate(grids):
            for line, row in enumerate(grid):
                for text in {text_of(value) for value in row if value is not None}:
                    self._rows[text].append((number, line))

    def texts(self) -> set[str]:
        """Everything that stands in a cell."""
        return set(self._rows)

    def shows(self, keys: Sequence[str], number: str, near: float) -> bool:
        """Tell whether a cell holds the number with every key in its row or above its column.

        `number` is the text of a golden file; an empty one asks for an empty cell in the row.
        """
        return any(
            all(key in self._around(place, line, column) for key in keys)
            for place, line in self._lines(keys)
            for column, value in enumerate(self.grids[place][line])
            if _is(value, number, near)
        )

    def _lines(self, keys: Sequence[str]) -> Iterator[tuple[int, int]]:
        """The rows that hold one of the keys."""
        yield from sorted({where for key in keys for where in self._rows.get(key, [])})

    def _around(self, place: int, line: int, column: int) -> set[str]:
        """The texts left of a cell, and those above it.

        A heading over some columns stands in the first of them.
        """
        grid = self.grids[place]
        found = {text_of(value) for value in grid[line][:column] if value is not None}
        for row in grid[:line]:
            heading = next(
                (value for value in reversed(row[: column + 1]) if value is not None), None
            )
            found.add(text_of(heading))
        return found


def _is(value: Any, number: str, near: float) -> bool:
    if number == "" or value is None:
        return number == "" and value is None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    wanted = float(number)
    return abs(value - wanted) <= max(near * 1.000001, abs(wanted) * EXACT)
