"""Reads rendered workbooks as a person would: cells, tables and charts, without `layout.json`.

Nothing here uses the `read` of the binding, so a mistake that render and read share is still found.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

SOFFICE = shutil.which("soffice")
NO_SOFFICE = "LibreOffice (`soffice`) is not installed; it opens the rendered workbooks"
needs_soffice = pytest.mark.skipif(SOFFICE is None, reason=NO_SOFFICE)
# CI installs LibreOffice where this is set; there a skip would hide that no file was ever opened.
if os.environ.get("HARNESS_REQUIRE_SOFFICE") == "1" and SOFFICE is None:
    raise RuntimeError(f"HARNESS_REQUIRE_SOFFICE=1, but {NO_SOFFICE}")

type Grid = list[list[Any]]


def grids(path: Path) -> dict[str, Grid]:
    """The values of every sheet, in the order of the sheets."""
    book = load_workbook(path, data_only=True)
    return {sheet.title: [list(row) for row in sheet.values] for sheet in book.worksheets}


def trimmed(row: Sequence[Any]) -> list[Any]:
    """A row without the empty cells at its end."""
    kept = list(row)
    while kept and kept[-1] is None:
        kept.pop()
    return kept


def rows_of(grid: Grid, first: Any) -> list[list[Any]]:
    """Every row whose first cell holds a value."""
    return [trimmed(row) for row in grid if row and row[0] == first]


def below(grid: Grid, text: str) -> Any:
    """The cell below the one that holds a text, which stands there once."""
    found = [
        (number, column)
        for number, row in enumerate(grid)
        for column, value in enumerate(row)
        if value == text
    ]
    assert len(found) == 1, f"`{text}` stands in {len(found)} cells"
    number, column = found[0]
    return grid[number + 1][column] if number + 1 < len(grid) else None


def area(book: Any, reference: str) -> list[Any]:
    """The values of `'Sheet'!$A$1:$B$2`."""
    sheet, _, cells = reference.rpartition("!")
    left, top, right, bottom = range_boundaries(cells.replace("$", ""))
    rows = book[sheet.strip("'").replace("''", "'")].iter_rows(
        top, bottom, left, right, values_only=True
    )
    return [value for row in rows for value in row]


def charts(book: Any) -> Iterator[tuple[str, Any]]:
    """Every native chart with its kind."""
    for sheet in book.worksheets:
        for chart in sheet._charts:
            kind = str(chart.tagname).removesuffix("Chart")
            yield (f"{kind}/{chart.type}" if kind == "bar" else kind), chart


def points(book: Any, chart: Any) -> list[Any]:
    """The numbers that a chart draws, through its own references; empty cells are left out."""
    found: list[Any] = []
    for series in chart.ser:
        numbers = series.yVal if series.yVal is not None else series.val
        found += [value for value in area(book, numbers.numRef.f) if value is not None]
    return found


def converted(files: Sequence[Path], work: Path) -> list[Path]:
    """Open workbooks in LibreOffice and save them again, with a profile of its own."""
    assert SOFFICE is not None
    out = work / "converted"
    done = subprocess.run(
        [
            SOFFICE,
            f"-env:UserInstallation={(work / 'profile').as_uri()}",
            "--headless",
            "--norestore",
            "--convert-to",
            "xlsx",
            "--outdir",
            str(out),
            *map(str, files),
        ],
        capture_output=True,
        text=True,
        timeout=110,
        check=False,
    )
    found = [out / path.name for path in files]
    assert all(path.is_file() for path in found), f"{done.stdout}\n{done.stderr}"
    return found
