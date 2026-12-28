"""Fonts, fills, number formats and names of the workbooks."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from openpyxl.cell.cell import Cell
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.worksheet import Worksheet

from harness.core.artifacts.reporting import ConditionalFormat
from harness.core.report.models import Value

WORDS: Mapping[str, Mapping[str, str]] = {
    "vi": {
        "total": "Tổng cộng",
        "data": "Dữ liệu",
        "chart": "Số liệu biểu đồ",
        "series": "Giá trị",
    },
    "en": {"total": "Total", "data": "Data", "chart": "Chart data"},
}
DATES = {"vi": "dd/mm/yyyy", "en": "yyyy-mm-dd"}
TITLE = Font(bold=True, size=16)
HEADING = Font(bold=True, size=12)
BOLD = Font(bold=True)
NUMBER = Font(bold=True, size=18)
MUTED = Font(color="595959")
FILL = PatternFill("solid", start_color="DDEBF7", end_color="DDEBF7")
LINE = Border(top=Side(style="thin", color="7F7F7F"))
WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center")
LEFT = Alignment(horizontal="left")
RIGHT = Alignment(horizontal="right")
FILLS = {"good": "C6EFCE", "warning": "FFEB9C", "bad": "FFC7CE"}
OPERATORS = {
    "<": "lessThan",
    "<=": "lessThanOrEqual",
    ">": "greaterThan",
    ">=": "greaterThanOrEqual",
    "=": "equal",
    "<>": "notEqual",
}
FORBIDDEN = re.compile(r"[\\/*?:\[\]]")
MAX_NAME = 31
WIDTHS = (10, 48)


def sheet_name(text: str, taken: list[str]) -> str:
    """Return a name that Excel accepts and no other sheet has."""
    clean = FORBIDDEN.sub(" ", text).strip().strip("'") or "Sheet"
    name, number = clean[:MAX_NAME], 1
    while name.lower() in {item.lower() for item in taken}:
        number += 1
        tail = f" ({number})"
        name = clean[: MAX_NAME - len(tail)] + tail
    return name


def put(cell: Cell, value: Value, language: str, number_format: str | None = None) -> None:
    """Write a value. Text stays text, also when it starts like a formula."""
    if isinstance(value, Decimal):
        whole = value == value.to_integral_value()
        cell.value = int(value) if whole else float(value)
    elif isinstance(value, dt.datetime):
        cell.value = value.replace(tzinfo=None)
        cell.number_format = f"{DATES[language]} hh:mm"
    elif isinstance(value, dt.date):
        cell.value = value
        cell.number_format = DATES[language]
    elif isinstance(value, str):
        cell.value = value
        cell.data_type = "s"
    else:
        cell.value = value
    if number_format and isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        cell.number_format = number_format


def head(cell: Cell, text: str) -> None:
    """Write a column header."""
    cell.value = text
    cell.data_type = "s"
    cell.font = BOLD
    cell.fill = FILL


def highlight(sheet: Worksheet, area: str, rule: ConditionalFormat) -> None:
    """Colour the cells of an area that meet a rule."""
    found = re.match(r"(<=|>=|<>|<|>|=) ?(.+)", rule.when)
    assert found is not None  # noqa: S101 - the model checked the pattern
    colour = FILLS[rule.style]
    fill = PatternFill("solid", start_color=colour, end_color=colour)
    sheet.conditional_formatting.add(
        area, CellIsRule(operator=OPERATORS[found[1]], formula=[found[2]], fill=fill)
    )


def fit(sheet: Worksheet, first_row: int = 1) -> None:
    """Make the columns wide enough for what stands in them, within limits.

    A merged cell has room beside its own column, so it does not count.
    """
    merged = {(area.min_row, area.min_col) for area in sheet.merged_cells.ranges}
    widths: dict[str, int] = {}
    for row in sheet.iter_rows(min_row=first_row):
        for cell in row:
            if cell.value is None or not hasattr(cell, "column_letter"):
                continue
            if (cell.row, cell.column) in merged:
                continue
            size = len(shown(cell.value)) + 2
            widths[cell.column_letter] = max(widths.get(cell.column_letter, 0), size)
    low, high = WIDTHS
    for letter, width in widths.items():
        sheet.column_dimensions[letter].width = min(max(width, low), high)


def shown(value: Any) -> str:
    """Return about what the reader sees, for its length."""
    if isinstance(value, dt.date):
        return "dd/mm/yyyy"
    if isinstance(value, int | float):
        return f"{value:,.2f}".removesuffix(".00")
    return str(value)
