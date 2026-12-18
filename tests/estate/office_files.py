"""Readers for the parts of Office files that openpyxl does not read.

Written from the public Microsoft formats, apart from the code that writes the workbooks:
MS-OVBA (VBA project), MS-XLS (BIFF8 records of `.xls`) and MS-QDEFF (Power Query).
Nothing here runs a macro, a formula or a query.
"""

from __future__ import annotations

import base64
import io
import math
import re
import struct
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import olefile
from openpyxl.xml.functions import fromstring

# --- VBA project (MS-OVBA) ----------------------------------------------------------------------


def decompress(data: bytes) -> bytes:
    """Decompress a `CompressedContainer` (MS-OVBA 2.4.1)."""
    assert data[:1] == b"\x01", "not a compressed container"
    result = bytearray()
    at = 1
    while at < len(data):
        (header,) = struct.unpack_from("<H", data, at)
        assert header >> 12 & 0b111 == 0b011, "wrong signature of a chunk"
        end = min(at + (header & 0x0FFF) + 3, len(data))
        at += 2
        start = len(result)
        if not header >> 15:  # raw chunk
            result += data[at:end]
            at = end
        while at < end:
            flags = data[at]
            at += 1
            for bit in range(8):
                if at >= end:
                    break
                if not flags >> bit & 1:
                    result.append(data[at])
                    at += 1
                    continue
                (token,) = struct.unpack_from("<H", data, at)
                at += 2
                bits = max(math.ceil(math.log2(len(result) - start)), 4)
                offset = (token >> (16 - bits)) + 1
                for _ in range((token & 0xFFFF >> bits) + 3):
                    result.append(result[-offset])
    return bytes(result)


def vba_modules(project: bytes) -> dict[str, str]:
    """Source text of every module in a `vbaProject.bin`, by module name."""
    with olefile.OleFileIO(io.BytesIO(project)) as ole:
        data = decompress(ole.openstream("VBA/dir").read())
        encoding, name, stream = "cp1252", "", ""
        modules = {}
        at = 0
        while at + 6 <= len(data):
            record, size = struct.unpack_from("<HI", data, at)
            body = data[at + 6 : at + 6 + size]
            match record:
                case 0x0003:  # PROJECTCODEPAGE
                    encoding = f"cp{struct.unpack('<H', body)[0]}"
                case 0x0009:  # PROJECTVERSION is two bytes longer than its size says
                    size += 2
                case 0x0019:  # MODULENAME
                    name = body.decode(encoding)
                case 0x001A:  # MODULESTREAMNAME
                    stream = body.decode(encoding)
                case 0x0031:  # MODULEOFFSET: the source starts after the compiled code
                    (offset,) = struct.unpack("<I", body)
                    source = ole.openstream(f"VBA/{stream}").read()[offset:]
                    modules[name] = decompress(source).decode(encoding)
            at += 6 + size
    return modules


# --- Power Query (MS-QDEFF) ---------------------------------------------------------------------


def power_query(workbook: Path) -> str | None:
    """The M text of a workbook, or None when it has no query."""
    with zipfile.ZipFile(workbook) as package:
        for name in sorted(package.namelist()):
            if not re.fullmatch(r"customXml/item\d+\.xml", name):
                continue
            root = fromstring(package.read(name))
            if root.tag == "{http://schemas.microsoft.com/DataMashup}DataMashup":
                data = base64.b64decode(root.text or "", validate=True)
                version, size = struct.unpack_from("<II", data)
                assert version == 0
                with zipfile.ZipFile(io.BytesIO(data[8 : 8 + size])) as parts:
                    return parts.read("Formulas/Section1.m").decode("utf-8-sig")
    return None


# --- `.xls` (MS-XLS) ----------------------------------------------------------------------------


@dataclass(slots=True)
class XlsSheet:
    """Values and formulas of a sheet, by row and column from 0."""

    values: dict[tuple[int, int], str | float] = field(default_factory=dict)
    formulas: dict[tuple[int, int], bytes] = field(default_factory=dict)
    saved: dict[tuple[int, int], float | None] = field(default_factory=dict)
    """Saved results of formulas. None for a text, an empty result or an error."""

    def rows(self) -> list[list[object]]:
        """Constants as a grid. A formula or an empty cell is None."""
        cells = [*self.values, *self.formulas]
        height = max(row for row, _ in cells) + 1
        width = max(column for _, column in cells) + 1
        return [[self.values.get((r, c)) for c in range(width)] for r in range(height)]


class XlsFile:
    """Sheets of a BIFF8 workbook."""

    def __init__(self, path: Path) -> None:
        with olefile.OleFileIO(path) as ole:
            self.streams = ["/".join(parts) for parts in ole.listdir()]
            self._data: bytes = ole.openstream("Workbook").read()
        self.names: list[str] = []
        self._strings: list[str] = []
        self._externals: list[int] = []
        offsets = []
        for kind, body in self._records(0):
            if kind == 0x0085:  # BOUNDSHEET
                offsets.append(struct.unpack_from("<I", body)[0])
                self.names.append(self._text(body[7:], body[6])[0])
            elif kind == 0x00FC:  # SST, assumed to fit in one record
                self._strings = self._shared(body)
            elif kind == 0x0017:  # EXTERNSHEET
                count = struct.unpack_from("<H", body)[0]
                refs = [struct.unpack_from("<HHH", body, 2 + 6 * n) for n in range(count)]
                self._externals = [first for _, first, _ in refs]
        self.sheets = {
            name: self._sheet(offset) for name, offset in zip(self.names, offsets, strict=True)
        }

    def _records(self, at: int) -> Iterator[tuple[int, bytes]]:
        while True:
            kind, size = struct.unpack_from("<HH", self._data, at)
            if kind == 0x000A:  # EOF of this part of the stream
                return
            yield kind, self._data[at + 4 : at + 4 + size]
            at += 4 + size

    @staticmethod
    def _text(data: bytes, length: int) -> tuple[str, int]:
        """Read flags and characters. Returns the text and the bytes used."""
        wide = data[0] & 1
        assert not data[0] & 0b1100, "rich text is not expected here"
        end = 1 + length * (1 + wide)
        return data[1:end].decode("utf-16-le" if wide else "latin-1"), end

    def _shared(self, body: bytes) -> list[str]:
        found = []
        at = 8
        for _ in range(struct.unpack_from("<I", body, 4)[0]):
            (length,) = struct.unpack_from("<H", body, at)
            text, used = self._text(body[at + 2 :], length)
            found.append(text)
            at += 2 + used
        return found

    def _sheet(self, offset: int) -> XlsSheet:
        sheet = XlsSheet()
        for kind, body in self._records(offset):
            if kind not in (0x0006, 0x00FD, 0x0203, 0x027E):
                continue
            cell = struct.unpack_from("<HH", body)
            if kind == 0x0006:  # FORMULA
                (size,) = struct.unpack_from("<H", body, 20)
                sheet.formulas[cell] = body[22 : 22 + size]
                number = body[12:14] != b"\xff\xff"  # otherwise the result is not a number
                sheet.saved[cell] = struct.unpack_from("<d", body, 6)[0] if number else None
            elif kind == 0x00FD:  # LABELSST
                sheet.values[cell] = self._strings[struct.unpack_from("<I", body, 6)[0]]
            elif kind == 0x0203:  # NUMBER
                sheet.values[cell] = struct.unpack_from("<d", body, 6)[0]
            else:  # RK: a short number
                (short,) = struct.unpack_from("<i", body, 6)
                value = (
                    float(short >> 2)
                    if short & 2
                    else struct.unpack("<d", struct.pack("<Q", (short & 0xFFFFFFFC) << 32))[0]
                )
                sheet.values[cell] = value / 100 if short & 1 else value
        return sheet

    def looked_up_sheets(self, formula: bytes) -> set[str]:
        """Sheets whose ranges a `VLOOKUP` formula uses. Empty without that function."""
        if not re.search(rb"[\x22\x42\x62][\x03\x04]\x66\x00", formula):  # function number 102
            return set()
        areas = re.findall(rb"[\x3b\x5b\x7b](..)", formula, flags=re.S)  # PtgArea3d
        numbers = [struct.unpack("<H", area)[0] for area in areas]
        return {self.names[self._externals[n]] for n in numbers if n < len(self._externals)}
