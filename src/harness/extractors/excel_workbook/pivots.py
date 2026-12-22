"""Hand the pivots of a workbook to the recompute of the core (SPEC 6.4)."""

from __future__ import annotations

from typing import Any

from openpyxl.utils.cell import get_column_letter, range_boundaries

from harness.core.workbook.recompute import PivotData, key
from harness.extractors.excel_workbook.cells import Cells, block
from harness.extractors.excel_workbook.xml_parts import PivotPart, item_value


def pivot_data(cells: Cells, pivot: PivotPart) -> PivotData | None:
    """Return what recompute needs, or None when the data or the shown cells are not there."""
    source = pivot.source_name or (
        f"'{pivot.source_sheet}'!{pivot.source_ref}" if pivot.source_sheet else None
    )
    found = cells.range_of(source) if source else None
    shown = cells.sheet(pivot.sheet)
    data_sheet = cells.sheet(found[0]) if found else None
    if found is None or data_sheet is None or shown is None or not pivot.location:
        return None
    values = block(data_sheet.values, found[1])
    header = [str(value) for value in values[0]] if values else []
    records = [dict(zip(header, row, strict=False)) for row in values[1:]]
    left, top, _, _ = range_boundaries(pivot.location)
    first_row, first_column = top + pivot.first_data_row, left + pivot.first_data_col
    grid = shown.values

    def cached(down: int, across: int) -> Any:
        row, column = first_row + down - 1, first_column + across - 1
        if row >= len(grid) or column >= len(grid[row]):
            return None
        return grid[row][column]

    def cell_name(down: int, across: int) -> str:
        return f"{pivot.sheet}!{get_column_letter(first_column + across)}{first_row + down}"

    count = len(pivot.cache)
    return PivotData(
        name=pivot.name,
        sheet=pivot.sheet,
        fields=[item.name for item in pivot.cache],
        formulas={item.name: item.formula for item in pivot.cache if item.formula is not None},
        items={
            number: [item_value(pivot, number, at) for at in range(len(field.items))]
            for number, field in enumerate(pivot.fields[:count])
        },
        hidden={
            number: {
                key(item_value(pivot, number, at)) for at, (_, h) in enumerate(field.items) if h
            }
            for number, field in enumerate(pivot.fields[:count])
        },
        rows=pivot.rows,
        columns=pivot.columns,
        data=[(value.field, value.subtotal, value.show_as) for value in pivot.data],
        row_items=[(kind, repeated, 0, members) for kind, repeated, members in pivot.row_items],
        column_items=pivot.column_items,
        records=records,
        cached=cached,
        cell_name=cell_name,
    )
