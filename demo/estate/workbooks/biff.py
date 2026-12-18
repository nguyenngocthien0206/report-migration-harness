"""Writes `.xls` workbooks: values, formulas with saved results, column widths.

Record layouts and their sources: docs/REFERENCES.md, "BIFF8 workbook stream (MS-XLS)".
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import batched

from estate.workbooks.cfb import compound_file

MAX_RECORD = 8224
BLOCK = 32  # rows
ROW_HEIGHT = 300  # twips
GLOBALS, WORKSHEET = 0x0005, 0x0010
GENERAL, BOLD, WHOLE, DECIMALS = 15, 16, 17, 18  # numbers of the cell formats
BLANK = bytes([3, 0, 0, 0, 0, 0, 0xFF, 0xFF])  # the saved result ""
# Built-in number formats that a file has to spell out: `accounting` and `currency`.
FORMATS = {
    5: '"$"#,##0_);\\("$"#,##0\\)',
    6: '"$"#,##0_);[Red]\\("$"#,##0\\)',
    7: '"$"#,##0.00_);\\("$"#,##0.00\\)',
    8: '"$"#,##0.00_);[Red]\\("$"#,##0.00\\)',
    41: '_(* #,##0_);_(* \\(#,##0\\);_(* "-"_);_(@_)',
    42: '_("$"* #,##0_);_("$"* \\(#,##0\\);_("$"* "-"_);_(@_)',
    43: '_(* #,##0.00_);_(* \\(#,##0.00\\);_(* "-"??_);_(@_)',
    44: '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)',
}


@dataclass(frozen=True, slots=True)
class Formula:
    """Formula tokens and the saved result. The result None is the empty text."""

    tokens: bytes
    result: float | None


type Cell = str | float | Formula | None


@dataclass(frozen=True, slots=True)
class Sheet:
    """A sheet whose first row is a header. `formats` and `widths` are per column."""

    name: str
    rows: Sequence[Sequence[Cell]]
    formats: Sequence[int]
    widths: Sequence[int]


# --- formula tokens ------------------------------------------------------------------------------


def cell(row: int, column: int) -> bytes:
    """A relative reference to a cell of the same sheet, counted from 0."""
    return struct.pack("<BHH", 0x44, row, 0xC000 | column)


def area(reference: int, first: tuple[int, int], last: tuple[int, int]) -> bytes:
    """An absolute range `(row, column)` of the sheet with this number."""
    return struct.pack("<B5H", 0x3B, reference, first[0], last[0], first[1], last[1])


def whole(number: int) -> bytes:
    """A whole number."""
    return struct.pack("<BH", 0x1E, number)


def call(function: int, arguments: int) -> bytes:
    """Call a function on the last arguments."""
    return struct.pack("<BBH", 0x42, arguments, function)


def if_else(test: bytes, then: bytes, otherwise: bytes) -> bytes:
    """`IF(test, then, otherwise)`, with the jumps that skip the part that does not apply."""
    end = call(1, 3)
    skip = struct.pack("<BBH", 0x19, 0x08, len(otherwise) + 4 + len(end) - 1)
    last = struct.pack("<BBH", 0x19, 0x08, len(end) - 1)
    jump = struct.pack("<BBH", 0x19, 0x02, len(then) + len(skip))
    return test + jump + then + skip + otherwise + last + end


TIMES, DIVIDE, EQUALS = b"\x05", b"\x06", b"\x0b"
FALSE, EMPTY_TEXT = b"\x1d\x00", b"\x17\x00\x00"
VLOOKUP = 0x66


# --- records -------------------------------------------------------------------------------------


def _record(kind: int, data: bytes = b"") -> bytes:
    if len(data) > MAX_RECORD:
        raise ValueError(f"Record {kind:#06x} is too long: {len(data)} bytes.")
    return struct.pack("<HH", kind, len(data)) + data


def _words(kind: int, *values: int) -> bytes:
    return _record(kind, struct.pack(f"<{len(values)}H", *values))


def _text(text: str, size: str = "<H") -> bytes:
    return struct.pack(size, len(text)) + b"\x01" + text.encode("utf-16-le")


def _bof(kind: int) -> bytes:
    flags = bytes.fromhex("09C0000006030000")
    return _record(0x0809, struct.pack("<4H", 0x0600, kind, 0x0DBB, 0x07CC) + flags)


def _font(bold: bool = False) -> bytes:
    data = struct.pack("<5H4B", 220, 0, 0x7FFF, 700 if bold else 400, 0, 0, 2, 0xA3, 0)
    return _record(0x0031, data + _text("Calibri", "<B"))


def _format(font: int, number: int, style: bool = False) -> bytes:
    used = (bool(number) << 26) | (bool(font) << 27)
    kind = 0xFFF5 if style else 0x0001
    return _record(0x00E0, struct.pack("<3H3IH", font, number, kind, 0x20 | used, 0, 0, 0x20C0))


def _globals(sheets: Sequence[Sheet], strings: list[str], offsets: Sequence[int]) -> bytes:
    count = len(sheets)
    total = sum(isinstance(value, str) for s in sheets for row in s.rows for value in row)
    no_name = struct.pack("<HB", 2, 0)
    records = [
        _bof(GLOBALS),
        _words(0x00E1, 0x04B0),  # InterfaceHdr
        _words(0x00C1, 0),  # Mms
        _record(0x00E2),  # InterfaceEnd
        _record(0x005C, no_name.ljust(112, b" ")),  # WriteAccess
        _words(0x0042, 1200),  # CodePage
        _words(0x0161, 0),  # DSF
        _words(0x013D, *range(1, count + 1)),  # RRTabId
        *(_words(kind, 0) for kind in (0x0019, 0x0012, 0x0013, 0x01AF, 0x01BC)),  # no protection
        _words(0x003D, 0, 0, 24000, 12000, 0x0038, 0, 0, 1, 600),  # Window1
        _words(0x0040, 0),  # Backup
        _words(0x008D, 0),  # HideObj
        _words(0x0022, 0),  # Date1904
        _words(0x000E, 1),  # CalcPrecision: full
        _words(0x01B7, 0),  # RefreshAll
        _words(0x00DA, 0),  # BookBool
        *[_font()] * 4,
        _font(bold=True),  # number 5: there is no number 4
        *(_record(0x041E, struct.pack("<H", n) + _text(code)) for n, code in FORMATS.items()),
        *[_format(0, 0, style=True)] * 15,
        _format(0, 0),
        _format(5, 0),
        _format(0, 3),
        _format(0, 4),
        _record(0x0293, bytes([0x00, 0x80, 0x00, 0xFF])),  # Style: Normal
        _words(0x0160, 0),  # UsesELFs
        *(
            _record(0x0085, struct.pack("<IH", at, 0) + _text(sheet.name, "<B"))
            for at, sheet in zip(offsets, sheets, strict=True)
        ),
        _words(0x008C, 1, 84),  # Country: English Excel, Viet Nam
        _words(0x01AE, count, 0x0401),  # SupBook: this workbook
        # ExternSheet: one reference per sheet, with the number of the sheet.
        _words(0x0017, count, *(word for n in range(count) for word in (0, n, n))),
        _record(0x00FC, struct.pack("<II", total, len(strings)) + b"".join(map(_text, strings))),
        _record(0x000A),
    ]
    return b"".join(records)


def _cell(at: tuple[int, int], style: int, value: Cell, strings: dict[str, int]) -> bytes:
    place = struct.pack("<3H", *at, style)
    if value is None:
        return b""
    if isinstance(value, str):
        return _record(0x00FD, place + struct.pack("<I", strings[value]))
    if isinstance(value, Formula):
        result = BLANK if value.result is None else struct.pack("<d", value.result)
        size = struct.pack("<HIH", 0, 0, len(value.tokens))
        return _record(0x0006, place + result + size + value.tokens)
    return _record(0x0203, place + struct.pack("<d", value))


def _sheet(sheet: Sheet, start: int, strings: dict[str, int], active: bool) -> bytes:
    """Return the records of a sheet that starts at this position of the stream."""
    height, width = len(sheet.rows), len(sheet.formats)
    blocks = list(batched(enumerate(sheet.rows), BLOCK))
    before = [
        _words(0x000D, 1),  # CalcMode: automatic
        _words(0x000C, 100),  # CalcCount
        _words(0x000F, 1),  # CalcRefMode: A1
        _words(0x0011, 0),  # CalcIter
        _record(0x0010, struct.pack("<d", 0.001)),  # CalcDelta
        _words(0x005F, 1),  # CalcSaveRecalc
        _words(0x002A, 0),  # PrintRowCol
        _words(0x002B, 0),  # PrintGrid
        _words(0x0082, 1),  # GridSet
        _words(0x0080, 0, 0, 0, 0),  # Guts
        _words(0x0225, 0, ROW_HEIGHT),  # DefaultRowHeight
        _words(0x0081, 1),  # WsBool
        _record(0x0014),  # Header
        _record(0x0015),  # Footer
        _words(0x0083, 0),  # HCenter
        _words(0x0084, 0),  # VCenter
        _record(0x00A1, struct.pack("<8H2dH", 0, 100, 1, 1, 1, 4, 600, 600, 0.3, 0.3, 1)),  # Setup
    ]
    index_size = 4 + 16 + 4 * len(blocks)
    columns_at = start + len(_bof(WORKSHEET)) + index_size + len(b"".join(before))
    after = [
        _words(0x0055, 8),  # DefColWidth
        *(
            _words(0x007D, n, n, size * 256, GENERAL, 2, 0) for n, size in enumerate(sheet.widths)
        ),  # ColInfo
        _record(0x0200, struct.pack("<IIHHH", 0, height, 0, width, 0)),  # Dimensions
    ]
    cells = b""
    ends = []
    for block in blocks:
        cells_at = columns_at + len(b"".join(after)) + len(cells)
        data, ends_at = _block(block, sheet.formats, strings)
        cells += data
        ends.append(cells_at + ends_at)
    index = _record(0x020B, struct.pack(f"<4I{len(ends)}I", 0, 0, height, columns_at, *ends))
    view = _words(0x023E, 0x06B6 if active else 0x00B6, 0, 0, 64, 0, 0, 0, 0, 0)
    end = _record(0x000A)
    return b"".join([_bof(WORKSHEET), index, *before, *after, cells, view, end])


def _block(
    block: Sequence[tuple[int, Sequence[Cell]]], formats: Sequence[int], strings: dict[str, int]
) -> tuple[bytes, int]:
    """Return up to 32 rows with their directory, and where the directory starts."""
    width = len(formats)
    rows = [
        _record(0x0208, struct.pack("<6HBBH", row, 0, width, ROW_HEIGHT, 0, 0, 0, 1, GENERAL))
        for row, _ in block
    ]
    contents = [
        b"".join(
            _cell((row, column), formats[column] if row else BOLD, value, strings)
            for column, value in enumerate(values)
        )
        for row, values in block
    ]
    data = b"".join([*rows, *contents])
    distances = [len(b"".join(rows[1:])), *(len(content) for content in contents[:-1])]
    directory = struct.pack(f"<I{len(distances)}H", len(data), *distances)
    return data + _record(0x00D7, directory), len(data)


def xls(sheets: Sequence[Sheet]) -> bytes:
    """Return a workbook file. Sheet numbers in `area` count from 0."""
    texts = (value for s in sheets for row in s.rows for value in row if isinstance(value, str))
    strings = {text: number for number, text in enumerate(dict.fromkeys(texts))}
    position = len(_globals(sheets, list(strings), [0] * len(sheets)))
    offsets, parts = [], []
    for number, sheet in enumerate(sheets):
        offsets.append(position)
        parts.append(_sheet(sheet, position, strings, active=number == 0))
        position += len(parts[-1])
    return compound_file({"Workbook": _globals(sheets, list(strings), offsets) + b"".join(parts)})
