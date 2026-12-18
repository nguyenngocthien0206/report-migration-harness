"""Finishes a workbook written by openpyxl: cached results, pivots, Power Query and VBA."""

from __future__ import annotations

import datetime as dt
import io
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from openpyxl import Workbook

from estate.workbooks.mashup import Query, data_mashup, stored_zip
from estate.workbooks.pivot import (
    HEAD,
    MAIN,
    RELATIONS,
    Pivot,
    cache_definition,
    cache_records,
    pivot_table,
)
from estate.workbooks.vba import Module, vba_project

PACKAGE_RELATIONS = "http://schemas.openxmlformats.org/package/2006/relationships"
SPREADSHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml"
MACRO_WORKBOOK = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
VBA_TYPE = "application/vnd.ms-office.vbaProject"
VBA_RELATION = "http://schemas.microsoft.com/office/2006/relationships/vbaProject"
SAVED_AT = dt.datetime(2026, 7, 3, 9, 0)

type Cached = dict[tuple[str, str], float | str]


@dataclass(slots=True)
class Extras:
    """What openpyxl does not write. `cached` is the result of each formula cell."""

    cached: Cached = field(default_factory=dict)
    pivots: Sequence[Pivot] = ()
    query: Query | None = None
    modules: Sequence[Module] = ()


class _Parts:
    """The files of the package, with helpers for relations and content types."""

    def __init__(self, data: bytes) -> None:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.files = {name: archive.read(name) for name in archive.namelist()}

    def change(self, name: str, old: str, new: str) -> None:
        text = self.files[name].decode()
        if text.count(old) != 1:
            raise ValueError(f"{name} holds `{old}` {text.count(old)} times, not once.")
        self.files[name] = text.replace(old, new).encode()

    def relate(self, part: str, kind: str, target: str) -> str:
        """Add a relation of a part and return its id."""
        folder, _, name = part.rpartition("/")
        path = f"{folder}/_rels/{name}.rels"
        if path not in self.files:
            self.files[path] = (
                f'{HEAD}<Relationships xmlns="{PACKAGE_RELATIONS}"></Relationships>'.encode()
            )
        number = self.files[path].count(b"<Relationship ") + 1
        relation = f'<Relationship Id="rId{number}" Type="{kind}" Target="{target}"/>'
        self.change(path, "</Relationships>", f"{relation}</Relationships>")
        return f"rId{number}"

    def add(self, name: str, data: bytes | str, content_type: str) -> None:
        """Add a part with its content type."""
        self.files[name] = data.encode() if isinstance(data, str) else data
        override = f'<Override PartName="/{name}" ContentType="{content_type}"/>'
        self.change("[Content_Types].xml", "</Types>", f"{override}</Types>")


def finish(workbook: Workbook, extras: Extras) -> bytes:
    """Save a workbook with its extras. The same input always gives the same bytes."""
    workbook.properties.creator = workbook.properties.lastModifiedBy = "analyst"
    workbook.properties.created = SAVED_AT
    sink = io.BytesIO()
    workbook.save(sink)
    parts = _Parts(sink.getvalue())
    sheets = {name: f"xl/worksheets/sheet{n}.xml" for n, name in enumerate(workbook.sheetnames, 1)}
    core = "docProps/core.xml"
    parts.files[core] = re.sub(
        rb"(<dcterms:modified[^>]*>)[^<]*",
        rb"\g<1>" + f"{SAVED_AT.isoformat()}Z".encode(),
        parts.files[core],
    )
    for (sheet, cell), value in extras.cached.items():
        _cache(parts, sheets[sheet], cell, value)
    if extras.pivots:
        _add_pivots(parts, sheets, extras.pivots)
    if extras.query:
        _add_query(parts, sheets, extras.query)
    if extras.modules:
        parts.add("xl/vbaProject.bin", vba_project(list(extras.modules)), VBA_TYPE)
        parts.relate("xl/workbook.xml", VBA_RELATION, "vbaProject.bin")
        parts.change("[Content_Types].xml", f"{SPREADSHEET}.sheet.main+xml", MACRO_WORKBOOK)
    return stored_zip(parts.files)


def _cache(parts: _Parts, name: str, cell: str, value: float | str) -> None:
    """Write the last result of a formula, which openpyxl leaves empty."""
    pattern = re.compile(rf'<c r="{cell}"([^>]*)>(<f>.*?</f>)<v ?/>(?:</v>)?</c>')
    kind = ' t="str"' if isinstance(value, str) else ""
    shown = escape(value) if isinstance(value, str) else repr(value)
    text, count = pattern.subn(
        lambda match: f'<c r="{cell}"{match[1]}{kind}>{match[2]}<v>{shown}</v></c>',
        parts.files[name].decode(),
    )
    if count != 1:
        raise ValueError(f"{name} has no single formula in {cell}.")
    parts.files[name] = text.encode()


def _add_pivots(parts: _Parts, sheets: dict[str, str], pivots: Sequence[Pivot]) -> None:
    caches = ""
    for number, pivot in enumerate(pivots, start=1):
        cache, records = f"pivotCacheDefinition{number}.xml", f"pivotCacheRecords{number}.xml"
        table = f"xl/pivotTables/pivotTable{number}.xml"
        folder = "xl/pivotCache"
        relation = parts.relate(f"{folder}/{cache}", f"{RELATIONS}/pivotCacheRecords", records)
        definition = cache_definition(pivot, relation)
        parts.add(f"{folder}/{cache}", definition, f"{SPREADSHEET}.pivotCacheDefinition+xml")
        parts.add(
            f"{folder}/{records}", cache_records(pivot), f"{SPREADSHEET}.pivotCacheRecords+xml"
        )
        parts.add(table, pivot_table(pivot, number), f"{SPREADSHEET}.pivotTable+xml")
        parts.relate(table, f"{RELATIONS}/pivotCacheDefinition", f"../pivotCache/{cache}")
        parts.relate(
            sheets[pivot.sheet], f"{RELATIONS}/pivotTable", f"../pivotTables/pivotTable{number}.xml"
        )
        known = parts.relate(
            "xl/workbook.xml", f"{RELATIONS}/pivotCacheDefinition", f"pivotCache/{cache}"
        )
        caches += f'<pivotCache xmlns:r="{RELATIONS}" cacheId="{number}" r:id="{known}"/>'
    parts.change(
        "xl/workbook.xml", "</workbook>", f"<pivotCaches>{caches}</pivotCaches></workbook>"
    )


def _add_query(parts: _Parts, sheets: dict[str, str], query: Query) -> None:
    """Add the query, its connection, and the link to the table `tblData` that it fills."""
    parts.files["customXml/item1.xml"] = data_mashup(query).encode()
    parts.relate("xl/workbook.xml", f"{RELATIONS}/customXml", "../customXml/item1.xml")
    parts.add(
        "customXml/itemProps1.xml",
        f'{HEAD}<ds:datastoreItem ds:itemID="{{DE300000-0000-4000-8000-00000000DE31}}"'
        ' xmlns:ds="http://schemas.openxmlformats.org/officeDocument/2006/customXml">'
        '<ds:schemaRefs><ds:schemaRef ds:uri="http://schemas.microsoft.com/DataMashup"/>'
        "</ds:schemaRefs></ds:datastoreItem>",
        "application/vnd.openxmlformats-officedocument.customXmlProperties+xml",
    )
    parts.relate("customXml/item1.xml", f"{RELATIONS}/customXmlProps", "itemProps1.xml")
    connection = (
        "Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;"
        f'Location={query.name};Extended Properties=""'
    )
    parts.add(
        "xl/connections.xml",
        f'{HEAD}<connections xmlns="{MAIN}"><connection id="1" keepAlive="1"'
        f' name="Query - {query.name}" type="5" refreshedVersion="6" background="1"'
        f' saveData="1"><dbPr connection={quoteattr(connection)}'
        f' command="SELECT * FROM [{query.name}]"/></connection></connections>',
        f"{SPREADSHEET}.connections+xml",
    )
    parts.relate("xl/workbook.xml", f"{RELATIONS}/connections", "connections.xml")
    table = "xl/tables/table1.xml"
    text = parts.files[table].decode()
    columns = re.findall(r'<tableColumn id="(\d+)" name="([^"]+)"', text)
    for number, name in columns:
        old = f'<tableColumn id="{number}" name="{name}"'
        new = f'{old} uniqueName="{number}" queryTableFieldId="{number}"'
        parts.change(table, old, new)
    parts.change(table, ' displayName="tblData"', ' displayName="tblData" tableType="queryTable"')
    fields = "".join(
        f'<queryTableField id="{number}" name="{name}" tableColumnId="{number}"/>'
        for number, name in columns
    )
    parts.add(
        "xl/queryTables/queryTable1.xml",
        f'{HEAD}<queryTable xmlns="{MAIN}" name="ExternalData_1" connectionId="1"'
        ' autoFormatId="16" applyNumberFormats="0" applyBorderFormats="0" applyFontFormats="0"'
        ' applyPatternFormats="0" applyAlignmentFormats="0" applyWidthHeightFormats="0">'
        f'<queryTableRefresh nextId="{len(columns) + 1}"><queryTableFields'
        f' count="{len(columns)}">{fields}</queryTableFields></queryTableRefresh></queryTable>',
        f"{SPREADSHEET}.queryTable+xml",
    )
    parts.relate(table, f"{RELATIONS}/queryTable", "../queryTables/queryTable1.xml")
