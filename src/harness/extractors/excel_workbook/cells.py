"""Read sheets, tables, names, formulas and saved values with openpyxl (SPEC 6.4).

The workbook is opened twice: once for the formulas and once for the values Excel saved with
them. Nothing is recalculated.
"""

from __future__ import annotations

import datetime as dt
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter, range_boundaries
from openpyxl.worksheet.formula import ArrayFormula

from harness.errors import ConfigError
from harness.extractors.excel_workbook.package import modified_on

type Grid = list[list[Any]]


@dataclass(slots=True)
class SheetFacts:
    """One sheet: what the bundle lists, and the saved values for the other readers."""

    name: str
    used_range: str
    tables: list[dict[str, str]]
    named_ranges: list[dict[str, str]]
    values: Grid
    formulas: dict[str, str] = field(default_factory=dict)  # coordinate -> formula


@dataclass(slots=True)
class Cells:
    """Everything openpyxl reads from one workbook."""

    sheets: list[SheetFacts]
    modified: dt.date | None
    tables: dict[str, tuple[str, str]]  # table name -> (sheet, range)
    names: dict[str, str]  # defined name -> what it refers to

    def sheet(self, name: str) -> SheetFacts | None:
        """Return a sheet by its name."""
        return next((item for item in self.sheets if item.name == name), None)

    def range_of(self, source: str) -> tuple[str, str] | None:
        """Return (sheet, range) of a table, a defined name or a `'Sheet'!A1:B2` text."""
        if source in self.tables:
            return self.tables[source]
        text = self.names.get(source, source)
        sheet, bang, address = text.rpartition("!")
        if not bang:
            return None
        return sheet.strip("'").replace("''", "'"), address.replace("$", "")


def read_cells(path: Path, label: str | None = None) -> Cells:
    """Read the workbook. Unknown extensions only give warnings, which are not needed.

    `label` names the file in errors (the original of a converted copy).
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            formulas = load_workbook(path, data_only=False)
            saved = load_workbook(path, data_only=True)
        except Exception as error:  # openpyxl raises many kinds of error on a damaged part
            raise ConfigError(
                f"{label or path.name}: the workbook cannot be read ({error}). "
                "Open it in Excel, save it, and scan again."
            ) from error
    names = {name: str(item.attr_text) for name, item in formulas.defined_names.items()}
    tables: dict[str, tuple[str, str]] = {}
    sheets = []
    for sheet in formulas.worksheets:
        values = saved[sheet.title]
        for name, ref in sheet.tables.items():
            tables[name] = (sheet.title, str(ref))
        for name, item in sheet.defined_names.items():
            names.setdefault(name, str(item.attr_text))
        facts = SheetFacts(
            name=sheet.title,
            used_range=sheet.calculate_dimension(),
            tables=[
                {"name": name, "range": str(ref)} for name, ref in sorted(sheet.tables.items())
            ],
            named_ranges=[],
            values=[list(row) for row in values.iter_rows(values_only=True)],
        )
        for row in sheet.iter_rows():
            for cell in row:
                text = _formula(cell.value) if cell.data_type == "f" else None
                if text:
                    facts.formulas[cell.coordinate] = text
        sheets.append(facts)
    for name, text in sorted(names.items()):
        sheet_name = text.rpartition("!")[0].strip("'").replace("''", "'")
        target = next((item for item in sheets if item.name == sheet_name), None)
        if target is not None:
            target.named_ranges.append({"name": name, "refers_to": text})
    return Cells(sheets, modified_on(path), tables, names)


def _formula(value: Any) -> str | None:
    if isinstance(value, ArrayFormula):
        return str(value.text) if value.text else None
    if isinstance(value, str) and value.startswith("="):
        return value
    return None


def block(grid: Grid, area: str) -> Grid:
    """Return the values of a range of the sheet, such as `A1:E19`."""
    left, top, right, bottom = range_boundaries(area)
    return [
        [row[column - 1] if column - 1 < len(row) else None for column in range(left, right + 1)]
        for row in grid[top - 1 : bottom]
    ]


def header_width(grid: Grid) -> int:
    """Return how many columns the first row names, or 0 when it is not a header row."""
    if not grid:
        return 0
    width = 0
    for value in grid[0]:
        if not isinstance(value, str) or not value.strip():
            break
        width += 1
    return width if width >= 2 else 0  # one text cell is a title


def data_rows(grid: Grid, width: int) -> int:
    """Return the rows below the header that hold a value, up to the first empty one."""
    count = 0
    for row in grid[1:]:
        if all(value is None for value in row[:width]):
            break
        count += 1
    return count


def area(width: int, rows: int) -> str:
    """Return the range from A1 of a header and its rows."""
    return f"A1:{get_column_letter(width)}{rows + 1}"
