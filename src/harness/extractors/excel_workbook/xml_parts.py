"""Read the parts of a SpreadsheetML package that openpyxl does not expose: pivots, charts and
connections (ECMA-376; facts in `docs/REFERENCES.md`, "Pivot tables in SpreadsheetML" and "Excel
workbook extraction"). Nothing is evaluated or refreshed.
"""

from __future__ import annotations

import posixpath
import zipfile
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree

from openpyxl.styles.numbers import BUILTIN_FORMATS

from harness.errors import ConfigError
from harness.extractors.excel_workbook.package import parse_xml
from harness.extractors.excel_workbook.package import part as read_part

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DOC_RELS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
DRAWING = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
VALUES_FIELD = -2


@dataclass(slots=True)
class CacheField:
    """One field of a pivot cache, with its shared items as plain values."""

    name: str
    items: list[Any]
    formula: str | None


@dataclass(slots=True)
class PivotField:
    """One pivot field: its axis and, per item, the shared item index and whether it is hidden."""

    axis: str | None
    items: list[tuple[int, bool]]


@dataclass(slots=True)
class DataField:
    """One value of a pivot."""

    caption: str
    field: int
    subtotal: str
    show_as: str
    number_format: str | None


@dataclass(slots=True)
class PivotPart:
    """Everything that a pivot definition and its cache say."""

    name: str
    sheet: str
    location: str
    first_data_row: int
    first_data_col: int
    source_name: str | None
    source_sheet: str | None
    source_ref: str | None
    cache: list[CacheField]
    fields: list[PivotField]
    rows: list[int]
    columns: list[int]
    pages: list[tuple[int, int | None]]
    data: list[DataField]
    row_items: list[tuple[str | None, int, list[int]]]
    column_items: list[tuple[str | None, int, int, list[int]]]
    calculated_items: list[tuple[str, str]] = field(default_factory=list)
    grand_rows: bool = True
    grand_columns: bool = True


class Package:
    """A SpreadsheetML package, read part by part."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        """Read the list of sheets."""
        self.archive = archive
        self.names = set(archive.namelist())
        self.sheets: dict[str, str] = {}  # sheet name -> part
        self.damaged: list[str] = []  # parts that could not be read
        workbook = self.xml("xl/workbook.xml")
        targets = self.relations("xl/workbook.xml")
        if workbook is not None:
            for sheet in workbook.iter(f"{MAIN}sheet"):
                part = targets.get(sheet.get(f"{DOC_RELS}id", ""))
                if part:
                    self.sheets[str(sheet.get("name"))] = part

    def xml(self, part: str) -> ElementTree.Element | None:
        """Return the root of an XML part, or None."""
        if part not in self.names:
            return None
        try:
            return parse_xml(read_part(self.archive, part))
        except (ElementTree.ParseError, ConfigError):
            self.damaged.append(part)
            return None

    def relations(self, part: str, kind: str = "") -> dict[str, str]:
        """Return the targets of the relationships of a part, by id, as part names."""
        folder, name = posixpath.split(part)
        root = self.xml(posixpath.join(folder, "_rels", f"{name}.rels"))
        if root is None:
            return {}
        found = {}
        for relation in root.iter(f"{RELS}Relationship"):
            if kind and not str(relation.get("Type", "")).endswith(f"/{kind}"):
                continue
            if relation.get("TargetMode") == "External":
                continue
            target = str(relation.get("Target", ""))
            path = target.lstrip("/") if target.startswith("/") else posixpath.join(folder, target)
            found[str(relation.get("Id"))] = posixpath.normpath(path)
        return found

    def sheet_parts(self, kind: str) -> list[tuple[str, str]]:
        """Return (sheet name, part) for the parts of one kind that the sheets relate to."""
        return [
            (sheet, target)
            for sheet, part in self.sheets.items()
            for target in sorted(self.relations(part, kind).values())
        ]


def _plain(element: ElementTree.Element) -> Any:
    tag, value = element.tag.removeprefix(MAIN), element.get("v")
    if tag == "n" and value is not None:
        number = float(value)
        return (
            int(number) if number.is_integer() and "." not in value and "E" not in value else number
        )
    if tag == "b":
        return value in ("1", "true")
    if tag == "m":
        return None
    return value


def _flag(element: ElementTree.Element, name: str, default: bool) -> bool:
    value = element.get(name)
    return default if value is None else value in ("1", "true")


def _items(container: ElementTree.Element | None, tag: str) -> list[ElementTree.Element]:
    return [] if container is None else list(container.iter(f"{MAIN}{tag}"))


def _cache(package: Package, part: str) -> tuple[list[CacheField], ElementTree.Element | None]:
    root = package.xml(part)
    if root is None:
        return [], None
    fields = []
    for item in root.iter(f"{MAIN}cacheField"):
        shared = item.find(f"{MAIN}sharedItems")
        values = [] if shared is None else [_plain(child) for child in shared]
        fields.append(CacheField(str(item.get("name")), values, item.get("formula")))
    return fields, root.find(f"{MAIN}cacheSource/{MAIN}worksheetSource")


def _show_as(item: ElementTree.Element) -> str:
    """Return how a value is shown. Excel 2010 puts newer ones in an extension, and then
    leaves `showDataAs` out, so a missing attribute does not always mean `normal`."""
    for child in item.iter():
        if child is not item and child.get("pivotShowAs"):
            return str(child.get("pivotShowAs"))
    return str(item.get("showDataAs", "normal"))


def _number_format(value: str | None) -> str | None:
    if value is None:
        return None
    found = BUILTIN_FORMATS.get(int(value))
    return None if found in (None, "General") else found


def _axis_items(
    container: ElementTree.Element | None,
) -> list[tuple[str | None, int, int, list[int]]]:
    found = []
    for item in _items(container, "i"):
        indexes = [int(x.get("v", "0")) for x in item.iter(f"{MAIN}x")]
        found.append((item.get("t"), int(item.get("r", "0")), int(item.get("i", "0")), indexes))
    return found


def read_pivots(package: Package) -> list[PivotPart]:
    """Return every pivot of the workbook, in sheet order, then by part name."""
    found = []
    for sheet, part in package.sheet_parts("pivotTable"):
        root = package.xml(part)
        if root is None:
            continue
        caches = list(package.relations(part, "pivotCacheDefinition").values())
        cache, source = _cache(package, caches[0]) if caches else ([], None)
        location = root.find(f"{MAIN}location")
        fields = [
            PivotField(
                item.get("axis"),
                [
                    (int(entry.get("x", "0")), _flag(entry, "h", False))
                    for entry in _items(item.find(f"{MAIN}items"), "item")
                    if entry.get("t") in (None, "data")
                ],
            )
            for item in root.iter(f"{MAIN}pivotField")
        ]
        data = [
            DataField(
                str(item.get("name", "")),
                int(item.get("fld", "0")),
                str(item.get("subtotal", "sum")),
                _show_as(item),
                _number_format(item.get("numFmtId")),
            )
            for item in root.iter(f"{MAIN}dataField")
        ]
        rows = [(t, r, ix) for t, r, _, ix in _axis_items(root.find(f"{MAIN}rowItems"))]
        found.append(
            PivotPart(
                name=str(root.get("name")),
                sheet=sheet,
                location="" if location is None else str(location.get("ref", "")),
                first_data_row=0 if location is None else int(location.get("firstDataRow", "0")),
                first_data_col=0 if location is None else int(location.get("firstDataCol", "0")),
                source_name=None if source is None else source.get("name"),
                source_sheet=None if source is None else source.get("sheet"),
                source_ref=None if source is None else source.get("ref"),
                cache=cache,
                fields=fields,
                rows=[int(f.get("x", "0")) for f in _items(root.find(f"{MAIN}rowFields"), "field")],
                columns=[
                    int(f.get("x", "0")) for f in _items(root.find(f"{MAIN}colFields"), "field")
                ],
                pages=[
                    (
                        int(p.get("fld", "0")),
                        None if p.get("item") is None else int(p.get("item", "0")),
                    )
                    for p in _items(root.find(f"{MAIN}pageFields"), "pageField")
                ],
                data=data,
                row_items=rows,
                column_items=_axis_items(root.find(f"{MAIN}colItems")),
                calculated_items=[
                    (str(item.get("field", "")), str(item.get("formula", "")))
                    for item in _items(root.find(f"{MAIN}calculatedItems"), "calculatedItem")
                ],
                grand_rows=_flag(root, "rowGrandTotals", True),
                grand_columns=_flag(root, "colGrandTotals", True),
            )
        )
    return found


def field_name(pivot: PivotPart, number: int) -> str:
    """Return the name of a cache field by its index."""
    return pivot.cache[number].name if 0 <= number < len(pivot.cache) else f"field{number}"


def item_value(pivot: PivotPart, number: int, item: int) -> Any:
    """Return the shared item that a pivot field item points to."""
    shared = pivot.fields[number].items[item][0] if item < len(pivot.fields[number].items) else item
    values = pivot.cache[number].items if number < len(pivot.cache) else []
    return values[shared] if 0 <= shared < len(values) else None


def text(value: Any) -> str:
    """Return a shared item as text for the bundle."""
    if isinstance(value, str) and value.endswith("T00:00:00"):
        return value[:10]
    return "" if value is None else str(value)


def bundle_pivot(pivot: PivotPart) -> dict[str, Any]:
    """Return the `pivots[]` entry of the workbook bundle."""
    filters = []
    for number, chosen in pivot.pages:
        items = pivot.fields[number].items if number < len(pivot.fields) else []
        if chosen is not None:
            selected = [text(item_value(pivot, number, chosen))]
        else:
            selected = [
                text(item_value(pivot, number, at))
                for at, (_, hidden) in enumerate(items)
                if not hidden
            ]
        filters.append({"field": field_name(pivot, number), "selected": selected})
    source = pivot.source_name or f"'{pivot.source_sheet}'!{pivot.source_ref}"
    return {
        "name": pivot.name,
        "sheet": pivot.sheet,
        "cache_source": source,
        "rows": [field_name(pivot, n) for n in pivot.rows if n != VALUES_FIELD],
        "columns": [field_name(pivot, n) for n in pivot.columns if n != VALUES_FIELD],
        "values": [
            {
                "field": field_name(pivot, value.field),
                "aggregation": value.subtotal,
                "show_as": value.show_as,
                "number_format": value.number_format,
            }
            for value in pivot.data
        ],
        "filters": filters,
        "calculated_fields": [
            {"name": item.name, "formula": item.formula}
            for item in pivot.cache
            if item.formula is not None
        ],
        "calculated_items": [
            {"name": name, "formula": formula} for name, formula in pivot.calculated_items
        ],
        "grand_totals": {"rows": pivot.grand_rows, "columns": pivot.grand_columns},
    }


def hidden_items(pivot: PivotPart, number: int) -> list[str]:
    """Return the items of a page field that its filter hides."""
    items = pivot.fields[number].items if number < len(pivot.fields) else []
    return [text(item_value(pivot, number, at)) for at, (_, hidden) in enumerate(items) if hidden]


def read_charts(package: Package) -> list[dict[str, Any]]:
    """Return every chart: sheet, type, title and the range of its first series."""
    found = []
    for sheet, drawing in package.sheet_parts("drawing"):
        for part in sorted(package.relations(drawing, "chart").values()):
            root = package.xml(part)
            area = None if root is None else root.find(f"{CHART}chart/{CHART}plotArea")
            if root is None or area is None:
                continue
            kinds = [child for child in area if child.tag.endswith("Chart")]
            kind = _chart_type(kinds[0]) if kinds else "unknown"
            title = root.find(f"{CHART}chart/{CHART}title")
            words = [] if title is None else [t.text or "" for t in title.iter(f"{DRAWING}t")]
            series = area.find(f".//{CHART}ser/{CHART}val//{CHART}f")
            found.append(
                {
                    "sheet": sheet,
                    "type": kind,
                    "title": "".join(words) or None,
                    "series_from": "" if series is None else (series.text or ""),
                }
            )
    return found


def _chart_type(element: ElementTree.Element) -> str:
    name = element.tag.removeprefix(CHART).removesuffix("Chart")
    if name in ("bar", "bar3D"):
        direction = element.find(f"{CHART}barDir")
        grouping = element.find(f"{CHART}grouping")
        word = "column" if direction is not None and direction.get("val") == "col" else "bar"
        group = "clustered" if grouping is None else str(grouping.get("val", "clustered"))
        return f"{word}_{group}" + ("_3d" if name.endswith("3D") else "")
    return name.replace("3D", "_3d").lower()


def read_connections(package: Package) -> list[dict[str, Any]]:
    """Return the data connections: name, connection text and command."""
    root = package.xml("xl/connections.xml")
    if root is None:
        return []
    found = []
    for item in root.iter(f"{MAIN}connection"):
        database = item.find(f"{MAIN}dbPr")
        connection = "" if database is None else str(database.get("connection", ""))
        command = "" if database is None else str(database.get("command", ""))
        found.append(
            {
                "id": str(item.get("id", "")),
                "name": str(item.get("name", "")),
                "connection": connection,
                "command": command,
            }
        )
    return found


def query_tables(package: Package) -> dict[str, str]:
    """Return the sheets whose table a connection loads, with the id of that connection."""
    found = {}
    for sheet, table in package.sheet_parts("table"):
        for part in package.relations(table, "queryTable").values():
            root = package.xml(part)
            if root is not None and root.get("connectionId"):
                found[sheet] = str(root.get("connectionId"))
    return found
