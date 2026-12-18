"""Writes pivot tables (SpreadsheetML) with their cache and the cells that show them."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from xml.sax.saxutils import quoteattr

from estate.tables import Table, sort_key

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELATIONS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
VALUES_FIELD = -2  # the place of the data fields on an axis

type Cell = str | int | float | dt.date | None


@dataclass(frozen=True, slots=True)
class DataField:
    """A summed or counted column. `formula` makes it one sum divided by another."""

    name: str
    caption: str
    number_format: int = 3  # #,##0
    formula: tuple[str, str] | None = None
    count: bool = False


@dataclass(frozen=True, slots=True)
class Pivot:
    """One pivot table over an Excel table."""

    name: str
    sheet: str
    source: str
    table: Table
    row: str
    values: tuple[DataField, ...]
    column: str | None = None
    page: str | None = None
    hidden: frozenset[str] = field(default_factory=frozenset)
    anchor_row: int = 3  # below the page filter and an empty row

    def items(self, name: str) -> list[Any]:
        """Return the sorted distinct values of a column."""
        at = self.table.columns.index(name)
        found = {row[at] for row in self.table.rows}
        return [value for (value,) in sorted(((value,) for value in found), key=sort_key)]

    def _total(self, value: DataField, row: Any, column: Any) -> Any:
        rows = [
            item
            for item in self.table.dicts()
            if (row is None or item[self.row] == row)
            and (column is None or item[self.column or ""] == column)
            and (self.page is None or item[self.page] not in self.hidden)
        ]
        if not rows:
            return None
        if value.count:
            return len(rows)
        if value.formula:
            top, bottom = (sum(item[name] for item in rows) for name in value.formula)
            return Decimal(top) / Decimal(bottom) if bottom else None
        return sum(item[value.name] for item in rows)

    def shown_rows(self) -> list[Any]:
        """Return the row items that keep data after the page filter."""
        at, page = self.table.columns.index(self.row), self.page
        if page is None:
            return self.items(self.row)
        filter_at = self.table.columns.index(page)
        kept = {row[at] for row in self.table.rows if row[filter_at] not in self.hidden}
        return [value for value in self.items(self.row) if value in kept]

    @property
    def header_rows(self) -> int:
        """Number of rows above the first data row."""
        if self.column is None:
            return 1
        return 2 + (len(self.values) > 1)

    def cells(self) -> list[list[Cell]]:
        """Return what Excel shows, from the anchor cell on."""
        columns = [*self.items(self.column), None] if self.column else [None]
        captions = [value.caption for value in self.values]
        grid: list[list[Cell]] = []
        if self.column is None:
            grid.append(["Row Labels", *captions])
        else:
            corner = captions[0] if len(captions) == 1 else None
            grid.append([corner, "Column Labels"])
            names: list[Cell] = []
            for column in columns:
                if len(captions) == 1:
                    names.append("Grand Total" if column is None else column)
                elif column is None:
                    names += [f"Total {caption}" for caption in captions]
                else:
                    names += [column, *[None] * (len(captions) - 1)]
            grid.append([None if len(captions) > 1 else "Row Labels", *names])
            if len(captions) > 1:
                several = captions * (len(columns) - 1)
                grid.append(["Row Labels", *several, *[None] * len(captions)])
        for row in [*self.shown_rows(), None]:
            line: list[Cell] = ["Grand Total" if row is None else row]
            for column in columns:
                line += [_number(self._total(value, row, column)) for value in self.values]
            grid.append(line)
        return grid


def _number(value: Any) -> Cell:
    return float(value) if isinstance(value, Decimal) else value


def column_letter(number: int) -> str:
    """Return the letters of a column, from 1."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _numeric(values: list[Any]) -> bool:
    return all(isinstance(value, int | float | Decimal) for value in values)


def _plain(value: Any) -> str:
    if isinstance(value, dt.datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dt.date):
        return f"{value.isoformat()}T00:00:00"
    return repr(float(value)) if isinstance(value, Decimal) else str(value)


def _tag(value: Any) -> str:
    kind = "d" if isinstance(value, dt.date) else "n" if _numeric([value]) else "s"
    return f"<{kind} v={quoteattr(_plain(value))}/>"


def cache_definition(pivot: Pivot, records_relation: str) -> str:
    """Return `pivotCacheDefinition.xml`."""
    fields = []
    for name in pivot.table.columns:
        values = pivot.items(name)
        if _numeric(values):
            whole = all(value == int(value) for value in values)
            kind = ' containsInteger="1"' if whole else ""
            shared = (
                '<sharedItems containsSemiMixedTypes="0" containsString="0" containsNumber="1"'
                f'{kind} minValue="{_plain(min(values))}" maxValue="{_plain(max(values))}"/>'
            )
        else:
            dates = isinstance(values[0], dt.date)
            kind = ""
            if dates:
                after = values[-1] + dt.timedelta(days=1)
                kind = (
                    ' containsSemiMixedTypes="0" containsNonDate="0" containsDate="1"'
                    f' containsString="0" minDate="{_plain(values[0])}" maxDate="{_plain(after)}"'
                )
            items = "".join(_tag(value) for value in values)
            shared = f'<sharedItems{kind} count="{len(values)}">{items}</sharedItems>'
        number_format = 14 if values and isinstance(values[0], dt.date) else 0
        fields.append(
            f'<cacheField name={quoteattr(name)} numFmtId="{number_format}">{shared}</cacheField>'
        )
    for value in pivot.values:
        if value.formula:
            formula = quoteattr(" /".join(value.formula))
            fields.append(
                f'<cacheField name="{value.name}" numFmtId="0" formula={formula}'
                ' databaseField="0"/>'
            )
    return (
        f'{HEAD}<pivotCacheDefinition xmlns="{MAIN}" xmlns:r="{RELATIONS}"'
        f' r:id="{records_relation}" refreshedBy="analyst" refreshedDate="46206"'
        ' createdVersion="6" refreshedVersion="6" minRefreshableVersion="3"'
        f' recordCount="{len(pivot.table.rows)}">'
        f'<cacheSource type="worksheet"><worksheetSource name="{pivot.source}"/></cacheSource>'
        f'<cacheFields count="{len(fields)}">{"".join(fields)}</cacheFields>'
        "</pivotCacheDefinition>"
    )


def cache_records(pivot: Pivot) -> str:
    """Return `pivotCacheRecords.xml`."""
    lookup = []
    for name in pivot.table.columns:
        values = pivot.items(name)
        lookup.append(None if _numeric(values) else {v: n for n, v in enumerate(values)})
    rows = []
    for row in pivot.table.rows:
        cells = "".join(
            _tag(value) if known is None else f'<x v="{known[value]}"/>'
            for value, known in zip(row, lookup, strict=True)
        )
        rows.append(f"<r>{cells}</r>")
    return (
        f'{HEAD}<pivotCacheRecords xmlns="{MAIN}" xmlns:r="{RELATIONS}"'
        f' count="{len(rows)}">{"".join(rows)}</pivotCacheRecords>'
    )


def _pivot_field(pivot: Pivot, name: str) -> str:
    is_data = ' dataField="1"' if name in {value.name for value in pivot.values} else ""
    axis = {pivot.row: "axisRow", pivot.column: "axisCol", pivot.page: "axisPage"}.get(name)
    if axis is None:
        return f'<pivotField{is_data} showAll="0"/>'
    several = ' multipleItemSelectionAllowed="1"' if name == pivot.page and pivot.hidden else ""
    date = ' numFmtId="14"' if isinstance(pivot.items(name)[0], dt.date) else ""
    items = "".join(
        f'<item {'h="1" ' if name == pivot.page and value in pivot.hidden else ""}x="{number}"/>'
        for number, value in enumerate(pivot.items(name))
    )
    count = len(pivot.items(name)) + 1
    return (
        f'<pivotField axis="{axis}"{is_data}{date}{several} showAll="0">'
        f'<items count="{count}">{items}<item t="default"/></items></pivotField>'
    )


def _x(number: int) -> str:
    return f'<x v="{number}"/>' if number else "<x/>"


def _column_items(pivot: Pivot) -> list[str]:
    values = range(len(pivot.values))
    if pivot.column is None:
        if len(pivot.values) == 1:
            return ["<i/>"]
        return [f"<i{f' i="{n}"' if n else ''}>{_x(n)}</i>" for n in values]
    if len(pivot.values) == 1:
        found = [f"<i>{_x(number)}</i>" for number in range(len(pivot.items(pivot.column)))]
        return [*found, '<i t="grand"><x/></i>']
    found = []
    for number in range(len(pivot.items(pivot.column))):
        found.append(f"<i>{_x(number)}<x/></i>")
        found += [f'<i r="1" i="{n}">{_x(n)}</i>' for n in values if n]
    return found + [f'<i t="grand"{f' i="{n}"' if n else ""}><x/></i>' for n in values]


def pivot_table(pivot: Pivot, cache_id: int) -> str:
    """Return `pivotTable.xml`."""
    grid = pivot.cells()
    width = max(len(line) for line in grid)
    first, last = pivot.anchor_row, pivot.anchor_row + len(grid) - 1
    several_only = pivot.column is None and len(pivot.values) > 1
    location = (
        f'<location ref="A{first}:{column_letter(width)}{last}"'
        f' firstHeaderRow="{0 if several_only else 1}" firstDataRow="{pivot.header_rows}"'
        f' firstDataCol="1"{' rowPageCount="1" colPageCount="1"' if pivot.page else ""}/>'
    )
    names = list(pivot.table.columns)
    fields = [_pivot_field(pivot, name) for name in names]
    calculated = [value.name for value in pivot.values if value.formula]
    fields += [
        '<pivotField dataField="1" dragToRow="0" dragToCol="0" dragToPage="0" showAll="0"'
        ' defaultSubtotal="0"/>'
        for _ in calculated
    ]
    names += calculated
    order = {value: number for number, value in enumerate(pivot.items(pivot.row))}
    rows = [f"<i>{_x(order[value])}</i>" for value in pivot.shown_rows()]
    rows.append('<i t="grand"><x/></i>')
    axis = [names.index(pivot.column)] if pivot.column else []
    axis += [VALUES_FIELD] if len(pivot.values) > 1 else []
    columns = _column_items(pivot)
    column_fields = "".join(f'<field x="{number}"/>' for number in axis)
    page = (
        f'<pageFields count="1"><pageField fld="{names.index(pivot.page)}" hier="-1"/></pageFields>'
        if pivot.page
        else ""
    )
    data = "".join(
        f'<dataField name={quoteattr(value.caption)} fld="{names.index(value.name)}"'
        f"{' subtotal="count"' if value.count else ''}"
        f' baseField="0" baseItem="0" numFmtId="{value.number_format}"/>'
        for value in pivot.values
    )
    return (
        f'{HEAD}<pivotTableDefinition xmlns="{MAIN}" name="{pivot.name}" cacheId="{cache_id}"'
        ' applyNumberFormats="0" applyBorderFormats="0" applyFontFormats="0"'
        ' applyPatternFormats="0" applyAlignmentFormats="0" applyWidthHeightFormats="1"'
        ' dataCaption="Values" updatedVersion="6" minRefreshableVersion="3"'
        ' useAutoFormatting="1" itemPrintTitles="1" createdVersion="6" indent="0" outline="1"'
        f' outlineData="1" multipleFieldFilters="0">{location}'
        f'<pivotFields count="{len(fields)}">{"".join(fields)}</pivotFields>'
        f'<rowFields count="1"><field x="{names.index(pivot.row)}"/></rowFields>'
        f'<rowItems count="{len(rows)}">{"".join(rows)}</rowItems>'
        + (f'<colFields count="{len(axis)}">{column_fields}</colFields>' if axis else "")
        + f'<colItems count="{len(columns)}">{"".join(columns)}</colItems>{page}'
        f'<dataFields count="{len(pivot.values)}">{data}</dataFields>'
        '<pivotTableStyleInfo name="PivotStyleLight16" showRowHeaders="1" showColHeaders="1"'
        ' showRowStripes="0" showColStripes="0" showLastColumn="1"/></pivotTableDefinition>'
    )
