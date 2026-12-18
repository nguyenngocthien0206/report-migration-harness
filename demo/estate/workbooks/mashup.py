"""Writes a Power Query query into a workbook (MS-QDEFF)."""

from __future__ import annotations

import base64
import io
import struct
import zipfile
from dataclasses import dataclass
from xml.sax.saxutils import escape

XML = '<?xml version="1.0" encoding="utf-8"?>'
NAMESPACE = "http://schemas.microsoft.com/DataMashup"
PACKAGE = (
    f'{XML}<Package xmlns="{NAMESPACE}"><Version>2.72.0.0</Version>'
    "<MinVersion>1.5.3296.0</MinVersion><Culture>en-US</Culture></Package>"
)
CONTENT_TYPES = (
    f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="text/xml"/>'
    '<Default Extension="m" ContentType="application/x-ms-m"/></Types>'
)
PERMISSIONS = (
    f'{XML}<PermissionList xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
    ' xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
    "<CanEvaluateFuturePackages>false</CanEvaluateFuturePackages>"
    "<FirewallEnabled>true</FirewallEnabled>"
    '<WorkbookGroupType xsi:nil="true"/></PermissionList>'
)


@dataclass(frozen=True, slots=True)
class Query:
    """One query, loaded into an Excel table."""

    name: str
    text: str


def stored_zip(files: dict[str, bytes]) -> bytes:
    """Return a zip without compression and with fixed times, so that it is the same everywhere."""
    sink = io.BytesIO()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_STORED) as archive:
        for name, data in files.items():
            item = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            item.create_system = 0  # otherwise it names the operating system
            archive.writestr(item, data)
    return sink.getvalue()


def _block(data: bytes) -> bytes:
    return struct.pack("<I", len(data)) + data


def data_mashup(query: Query) -> str:
    """Return the custom XML part that holds the query."""
    section = f"section Section1;\r\n\r\nshared {query.name} = {query.text.strip()};"
    package = stored_zip(
        {
            "Config/Package.xml": PACKAGE.encode(),
            "[Content_Types].xml": CONTENT_TYPES.encode(),
            "Formulas/Section1.m": section.replace("\r\n", "\n").replace("\n", "\r\n").encode(),
        }
    )
    metadata = (
        f'{XML}<LocalPackageMetadataFile xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Items>'
        "<Item><ItemLocation><ItemType>AllFormulas</ItemType><ItemPath/></ItemLocation>"
        "<StableEntries/></Item>"
        "<Item><ItemLocation><ItemType>Formula</ItemType>"
        f"<ItemPath>Section1/{escape(query.name)}</ItemPath></ItemLocation><StableEntries>"
        '<Entry Type="IsPrivate" Value="l0"/><Entry Type="FillEnabled" Value="l1"/>'
        '<Entry Type="FillObjectType" Value="sTable"/><Entry Type="FillTarget" Value="stblData"/>'
        "</StableEntries></Item></Items></LocalPackageMetadataFile>"
    )
    stream = struct.pack("<I", 0) + _block(package) + _block(PERMISSIONS.encode())
    stream += _block(struct.pack("<I", 0) + _block(metadata.encode()) + _block(b""))
    stream += _block(bytes(1))  # no permission binding: default permissions
    content = base64.b64encode(stream).decode()
    return f'{XML}<DataMashup xmlns="{NAMESPACE}">{content}</DataMashup>'


def read_section(part: bytes) -> str:
    """Read the M text back from the custom XML part."""
    start, end = part.index(b">", part.index(b"<DataMashup")) + 1, part.index(b"</DataMashup>")
    stream = base64.b64decode(part[start:end])
    size = struct.unpack_from("<I", stream, 4)[0]
    with zipfile.ZipFile(io.BytesIO(stream[8 : 8 + size])) as archive:
        return archive.read("Formulas/Section1.m").decode()
