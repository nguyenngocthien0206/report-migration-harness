"""Put what the readers found into the parts of a workbook bundle (SPEC 5.4.1).

Which sheet holds the export, which sheets are kept by hand, which list a filter hides: these
are read from the cells, never from sheet names (Q-067).
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from openpyxl.utils.cell import get_column_letter, range_boundaries

from harness.extractors.excel_workbook.cells import (
    Cells,
    SheetFacts,
    area,
    block,
    data_rows,
    header_width,
)
from harness.extractors.excel_workbook.formulas import patterns
from harness.extractors.excel_workbook.xml_parts import PivotPart, bundle_pivot, hidden_items

MASHUP = "Microsoft.Mashup.OleDb"
_LOCATION = re.compile(r"Location=([^;]+)", re.I)
_MONTH = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")


@dataclass(frozen=True, slots=True)
class Link:
    """An export object that the workbook reads, and how the harness knows it."""

    object: str
    method: str
    confidence: float


@dataclass(slots=True)
class Layout:
    """The sheet with the export, its columns, and the sheets kept by hand."""

    snapshot: SheetFacts | None
    width: int
    rows: int
    pasted: list[str]  # the columns of the export, without the ones a formula fills
    manual: list[str]


def sheet_ref(name: str) -> str:
    """Return a sheet name as a formula writes it."""
    if re.fullmatch(r"[A-Za-z_][\w.]*", name):
        return name
    return "'" + name.replace("'", "''") + "'"


def layout(cells: Cells, pivots: Sequence[PivotPart], loaded: Mapping[str, str]) -> Layout:
    """Find the export: the largest sheet with a header row that is not a pivot."""
    views = {pivot.sheet for pivot in pivots}
    candidates = []
    for sheet in cells.sheets:
        width = header_width(sheet.values)
        rows = data_rows(sheet.values, width) if width else 0
        if sheet.name not in views and rows:
            candidates.append((sheet, width, rows))
    if not candidates:
        return Layout(None, 0, 0, [], [])
    snapshot, width, rows = max(candidates, key=lambda found: found[2])
    header = [str(value) for value in snapshot.values[0][:width]]
    filled = {re.sub(r"\d+$", "", coordinate) for coordinate in snapshot.formulas}
    pasted = [name for at, name in enumerate(header) if get_column_letter(at + 1) not in filled]
    manual = [
        sheet.name
        for sheet, size, _ in candidates
        if sheet is not snapshot
        and not sheet.formulas
        and sheet.name not in loaded
        and {str(value) for value in sheet.values[0][:size]} != set(header)
    ]
    return Layout(snapshot, width, rows, pasted, manual)


def sheets(cells: Cells, manual: Sequence[str]) -> list[dict[str, Any]]:
    """Return `sheets[]`."""
    return [
        {
            "name": sheet.name,
            "used_range": sheet.used_range,
            "tables": sheet.tables,
            "named_ranges": sheet.named_ranges,
            "manual": sheet.name in manual,
        }
        for sheet in cells.sheets
    ]


def formulas(cells: Cells, manual: Sequence[str]) -> list[dict[str, Any]]:
    """Return `formulas[]`, grouped by pattern."""
    found = [
        (sheet.name, coordinate, text)
        for sheet in cells.sheets
        for coordinate, text in sheet.formulas.items()
    ]
    headers = {}
    for sheet in cells.sheets:
        width = header_width(sheet.values)
        for at in range(width):
            headers[sheet.name, get_column_letter(at + 1)] = str(sheet.values[0][at])
    return patterns(found, manual, headers)


def _texts(column: Sequence[Any]) -> list[str]:
    return [_text(value) for value in column if value is not None]


def _text(value: Any) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, dt.datetime) and value.time() == dt.time():
        return value.date().isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def reference_data(cells: Cells, manual: Sequence[str], hidden: Sequence[str]) -> str | None:
    """Return the column of a hand-kept sheet that lists every item a filter hides."""
    if not hidden:
        return None
    for name in manual:
        sheet = cells.sheet(name)
        if sheet is None:
            continue
        width, rows = header_width(sheet.values), 0
        rows = data_rows(sheet.values, width)
        for at in range(width):
            values = _texts(
                [row[at] if at < len(row) else None for row in sheet.values[1 : rows + 1]]
            )
            if values and set(hidden) <= set(values):
                letter = get_column_letter(at + 1)
                return f"{sheet_ref(name)}!{letter}2:{letter}{rows + 1}"
    return None


def pivots(cells: Cells, found: Sequence[PivotPart], manual: Sequence[str]) -> list[dict[str, Any]]:
    """Return `pivots[]`, with the hand-kept lists that their filters hide."""
    result = []
    for pivot in found:
        entry = bundle_pivot(pivot)
        for item, (number, _) in zip(entry["filters"], pivot.pages, strict=True):
            item["reference_data"] = reference_data(cells, manual, hidden_items(pivot, number))
        result.append(entry)
    return result


def charts(found: Sequence[dict[str, Any]], pivots: Sequence[PivotPart]) -> list[dict[str, Any]]:
    """Return `charts[]`; a series inside a pivot is named by the pivot."""
    result = []
    for chart in found:
        series = str(chart["series_from"])
        sheet, _, address = series.rpartition("!")
        name = sheet.strip("'").replace("''", "'")
        for pivot in pivots:
            if pivot.sheet == name and pivot.location and _inside(address, pivot.location):
                series = pivot.name
                break
        result.append({**chart, "series_from": series})
    return result


def _inside(address: str, location: str) -> bool:
    try:
        left, top, right, bottom = range_boundaries(address.replace("$", ""))
        outer = range_boundaries(location)
    except (TypeError, ValueError):
        return False
    return outer[0] <= left and outer[1] <= top and right <= outer[2] and bottom <= outer[3]


def data_sources(
    connections: Sequence[dict[str, Any]],
    queries: Mapping[str, str],
    loaded: Mapping[str, str],
    shape: Layout,
    cells: Cells,
    links: Sequence[Link],
) -> list[dict[str, Any]]:
    """Return `data_sources[]`: connections, queries and the pasted export, with their links."""
    found: list[dict[str, Any]] = []
    sheet_of = {connection: sheet for sheet, connection in loaded.items()}
    named = set()
    for connection in connections:
        sheet = sheet_of.get(connection["id"])
        location = _LOCATION.search(connection["connection"])
        if MASHUP.lower() in connection["connection"].lower() and location:
            query = location[1]
            named.add(query)
            found.append(_source("power_query", query, sheet, cells, queries.get(query)))
        else:
            text = "; ".join(
                part for part in (connection["connection"], connection["command"]) if part
            )
            found.append(_source("connection", connection["name"], sheet, cells, text))
    for query, text in queries.items():
        if query not in named:
            found.append(_source("power_query", query, None, cells, text))
    snapshot = shape.snapshot
    if snapshot is not None and snapshot.name not in loaded:
        width = len(shape.pasted)
        found.append(
            {
                "kind": "pasted_sheet",
                "sheet": snapshot.name,
                "range": area(width, shape.rows),
                "linked_object": None,
                "link_method": None,
                "confidence": None,
            }
        )
    pasted = [entry for entry in found if entry["kind"] == "pasted_sheet"]
    for link in sorted(links, key=lambda item: (-item.confidence, item.object)):
        short = link.object.rpartition(".")[2].lower()
        if link.method == "query_text":
            fits = [entry for entry in found if short in str(entry.get("text") or "").lower()]
        else:
            fits = pasted or [entry for entry in found if entry.get("sheet")]
        for entry in fits[:1]:
            if entry["linked_object"] is None:
                entry.update(
                    linked_object=link.object, link_method=link.method, confidence=link.confidence
                )
    return found


def _source(
    kind: str, name: str, sheet: str | None, cells: Cells, text: str | None
) -> dict[str, Any]:
    facts = cells.sheet(sheet) if sheet else None
    return {
        "kind": kind,
        "name": name,
        "sheet": sheet,
        "range": facts.used_range if facts else None,
        "text": text,
        "linked_object": None,
        "link_method": None,
        "confidence": None,
    }


def snapshot(shape: Layout, modified: dt.date | None) -> dict[str, Any] | None:
    """Return `snapshot`: the export in the workbook, with hints of its date."""
    sheet = shape.snapshot
    if sheet is None:
        return None
    hints: dict[str, str] = {}
    if modified is not None:
        hints["file_modified"] = modified.isoformat()
    values = block(sheet.values, area(shape.width, shape.rows))
    for at, name in enumerate(values[0]):
        column = [row[at] for row in values[1:] if row[at] is not None]
        if column and all(_is_date(value) for value in column):
            hints[f"max_{_snake(str(name))}"] = max(_text(value) for value in column)
    return {
        "sheet": sheet.name,
        "range": area(shape.width, shape.rows),
        "rows": shape.rows,
        "as_of_hints": hints,
    }


def _is_date(value: Any) -> bool:
    return isinstance(value, dt.date) or (isinstance(value, str) and bool(_MONTH.match(value)))


def _snake(name: str) -> str:
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return re.sub(r"[^0-9a-zA-Z]+", "_", words).strip("_").lower()
