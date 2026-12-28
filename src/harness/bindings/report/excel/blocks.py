"""Writes the blocks of a page and remembers where each one stands."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from openpyxl.utils.cell import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from harness.bindings.report.excel.style import (
    BOLD,
    CENTER,
    FILL,
    LEFT,
    LINE,
    MUTED,
    NUMBER,
    RIGHT,
    WORDS,
    WRAP,
    head,
    highlight,
    put,
)
from harness.core.report.compute import place, row_place
from harness.core.report.models import ReportJob, Value, View

TEXT_WIDTH = 8  # columns that a text block spans
KPI_WIDTH = 3

type Placed = dict[str, Any]


class PageWriter:
    """Writes blocks below each other on one sheet."""

    def __init__(self, sheet: Worksheet, job: ReportJob, language: str, row: int) -> None:
        self.sheet, self.job, self.language, self.row = sheet, job, language, row

    def _format(self, name: str) -> str | None:
        return self.job.formatting.numbers.get(name)

    def _label(self, name: str) -> str:
        return self.job.label(name, self.language)

    def _cell(self, row: int, column: int, value: Value, name: str) -> None:
        put(self.sheet.cell(row, column), value, self.language, self._format(name))

    def text(self, words: str) -> Placed:
        """Write a text over some columns."""
        cell = self.sheet.cell(self.row, 1)
        put(cell, words, self.language)
        cell.alignment = WRAP
        self.sheet.merge_cells(
            start_row=self.row, end_row=self.row, start_column=1, end_column=TEXT_WIDTH
        )
        lines = sum(1 + len(line) // 100 for line in words.splitlines())
        self.sheet.row_dimensions[self.row].height = 15 * lines + 4
        placed = {"row": self.row}
        self.row += 2
        return placed

    def kpi(self, view: View, label: str) -> Placed:
        """Write a label with its number below."""
        (name,) = view.fields
        unit = self.job.formatting.units.get(name)
        put(self.sheet.cell(self.row, 1), f"{label} ({unit})" if unit else label, self.language)
        self.sheet.cell(self.row, 1).font = MUTED
        self._cell(self.row + 1, 1, view.cells.get(((), name)), name)
        number = self.sheet.cell(self.row + 1, 1)
        number.font, number.alignment = NUMBER, LEFT
        for row in (self.row, self.row + 1):  # both need more room than one column
            self.sheet.merge_cells(start_row=row, end_row=row, start_column=1, end_column=KPI_WIDTH)
        self._highlight(name, 1, self.row + 1, self.row + 1)
        placed = {"row": self.row + 1, "field": name}
        self.row += 3
        return placed

    def table(self, view: View) -> Placed:
        """Write a plain table."""
        top = self.row
        for column, name in enumerate(view.fields, 1):
            head(self.sheet.cell(top, column), self._label(name))
        for at in range(1, len(view.down) + 1):
            for column, name in enumerate(view.fields, 1):
                value = view.cells.get((row_place(at), name))
                self._cell(top + at, column, value, name)
                if isinstance(value, dt.date):
                    self.sheet.cell(top + at, column).alignment = LEFT
                elif _is_number(value):
                    self.sheet.cell(top, column).alignment = RIGHT
        last = top + len(view.down)
        for column, name in enumerate(view.fields, 1):
            self._highlight(name, column, top + 1, last)
        self.row = last + 2
        return {"row": top, "fields": list(view.fields), "rows": len(view.down)}

    def pivot(self, view: View, totals: tuple[bool, bool]) -> Placed:
        """Write a cross table: the keys of the columns above, one line of value names below them.

        `totals` says whether each row and each column has a total.
        """
        per_row, per_column = totals
        total = WORDS[self.language]["total"]
        top, left = self.row, len(view.row_fields)
        header = top + len(view.column_fields)  # the line with the value names
        across: list[tuple[Value, ...] | None] = list(view.across) if view.column_fields else [()]
        if per_row and view.column_fields:
            across.append(None)
        down: list[tuple[Value, ...] | None] = list(view.down)
        if per_column and view.row_fields:
            down.append(None)
        for number, name in enumerate(view.column_fields):
            line = top + number
            corner = max(left, 1)
            if left:
                head(self.sheet.cell(line, corner), self._label(name))
            for at, keys in enumerate(across):
                column = left + 1 + at * len(view.fields)
                cell = self.sheet.cell(line, column)
                if keys is not None:
                    put(cell, keys[number], self.language)
                elif number == 0:
                    put(cell, total, self.language)
                for extra in range(len(view.fields)):
                    self.sheet.cell(line, column + extra).fill = FILL
                    self.sheet.cell(line, column + extra).font = BOLD
                    self.sheet.cell(line, column + extra).alignment = CENTER
        for column, name in enumerate(view.row_fields, 1):
            head(self.sheet.cell(header, column), self._label(name))
        for at in range(len(across)):
            for number, name in enumerate(view.fields):
                column = left + 1 + at * len(view.fields) + number
                head(self.sheet.cell(header, column), self._label(name))
                self.sheet.cell(header, column).alignment = RIGHT
        for number, keys in enumerate(down, 1):
            line = header + number
            if keys is None:
                put(self.sheet.cell(line, 1), total, self.language)
            else:
                for column, value in enumerate(keys, 1):
                    self._cell(line, column, value, view.row_fields[column - 1])
                    self.sheet.cell(line, column).alignment = LEFT
            self._values(view, line, left, keys, across, bold=keys is None)
        last = header + len(down)
        for at in range(len(across)):
            for number, name in enumerate(view.fields):
                self._highlight(name, left + 1 + at * len(view.fields) + number, header + 1, last)
        self.row = last + 2
        return {
            "row": top,
            "row_fields": list(view.row_fields),
            "column_fields": list(view.column_fields),
            "fields": list(view.fields),
            "down": len(view.down) if view.row_fields else 1,
            "across": len(view.across) if view.column_fields else 1,
            "row_total": len(across) > len(view.across) and bool(view.column_fields),
            "column_total": down[-1:] == [None],
        }

    def _values(
        self,
        view: View,
        line: int,
        left: int,
        keys: tuple[Value, ...] | None,
        across: Sequence[tuple[Value, ...] | None],
        *,
        bold: bool,
    ) -> None:
        rows = () if keys is None else place(view.row_fields, keys)
        for at, columns in enumerate(across):
            other = () if columns is None else place(view.column_fields, columns)
            where = tuple(sorted((*rows, *other)))
            for number, name in enumerate(view.fields):
                column = left + 1 + at * len(view.fields) + number
                self._cell(line, column, view.cells.get((where, name)), name)
                if bold or columns is None:
                    self.sheet.cell(line, column).font = BOLD
        if bold:
            for column in range(1, left + len(across) * len(view.fields) + 1):
                self.sheet.cell(line, column).border = LINE
                self.sheet.cell(line, column).font = BOLD

    def _highlight(self, name: str, column: int, first: int, last: int) -> None:
        for rule in self.job.formatting.conditional:
            if rule.column == name and last >= first:
                letter = get_column_letter(column)
                highlight(self.sheet, f"{letter}{first}:{letter}{last}", rule)


def _is_number(value: Value) -> bool:
    return isinstance(value, int | float | Decimal) and not isinstance(value, bool)
