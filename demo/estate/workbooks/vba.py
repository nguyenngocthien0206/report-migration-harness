"""Writes `vbaProject.bin` (MS-OVBA) from module text. The code in it is never run.

Field values and their sources: docs/REFERENCES.md, "Synthetic legacy estate".
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Literal

from estate.workbooks.cfb import Tree, compound_file

CHUNK = 4096
CODE_PAGE = "cp1252"
PROJECT_ID = "{DE300000-0000-4000-8000-00000000DE30}"
WORKBOOK_BASE = "0{00020819-0000-0000-C000-000000000046}"
SHEET_BASE = "0{00020820-0000-0000-C000-000000000046}"
OLE_AUTOMATION = (
    "*\\G{00020430-0000-0000-C000-000000000046}#2.0#0#C:\\Windows\\System32\\stdole2.tlb"
    "#OLE Automation"
)


@dataclass(frozen=True, slots=True)
class Module:
    """One module. `document` modules belong to the workbook or a sheet."""

    name: str
    code: str
    kind: Literal["standard", "workbook", "sheet"] = "standard"

    def source(self) -> str:
        """Return the text with the hidden attributes, as a person exports it."""
        lines = [f'Attribute VB_Name = "{self.name}"']
        if self.kind != "standard":
            base = WORKBOOK_BASE if self.kind == "workbook" else SHEET_BASE
            lines += [
                f'Attribute VB_Base = "{base}"',
                "Attribute VB_GlobalNameSpace = False",
                "Attribute VB_Creatable = False",
                "Attribute VB_PredeclaredId = True",
                "Attribute VB_Exposed = True",
                "Attribute VB_TemplateDerived = False",
                "Attribute VB_Customizable = True",
            ]
        return "\r\n".join([*lines, *self.code.strip("\n").split("\n")]) + "\r\n"


def compress(data: bytes) -> bytes:
    """Compress into an MS-OVBA container. An empty input gives only the signature."""
    chunks = (data[start : start + CHUNK] for start in range(0, len(data), CHUNK))
    return b"\x01" + b"".join(_chunk(piece) for piece in chunks)


def _chunk(piece: bytes) -> bytes:
    tokens = b""
    position = 0
    while position < len(piece):
        flags, group = 0, b""
        for bit in range(8):
            if position >= len(piece):
                break
            length, offset = _match(piece, position)
            if length >= 3:
                bits = max((position - 1).bit_length(), 4)
                group += struct.pack("<H", (offset - 1) << (16 - bits) | (length - 3))
                flags |= 1 << bit
                position += length
            else:
                group += piece[position : position + 1]
                position += 1
        tokens += bytes([flags]) + group
    if len(tokens) >= CHUNK:
        if len(piece) < CHUNK:
            raise ValueError("A short chunk that does not shrink cannot be written.")
        return struct.pack("<H", 0x3000 | CHUNK - 1) + piece
    return struct.pack("<H", 0xB000 | len(tokens) + 2 - 3) + tokens


def _match(piece: bytes, position: int) -> tuple[int, int]:
    """Return the longest earlier copy of what follows, as length and distance."""
    if position == 0:
        return 0, 0
    bits = max((position - 1).bit_length(), 4)
    longest = min((0xFFFF >> bits) + 3, len(piece) - position)
    best = (0, 0)
    for start in range(position - 1, -1, -1):
        length = 0
        while length < longest and piece[start + length] == piece[position + length]:
            length += 1
        if length > best[0]:
            best = (length, position - start)
            if length == longest:
                break
    return best


def decompress(data: bytes) -> bytes:
    """Read a container back. Used to prove that the files hold the exported text."""
    if data[:1] != b"\x01":
        raise ValueError("This is not a compressed container.")
    result, at = bytearray(), 1
    while at < len(data):
        header = struct.unpack_from("<H", data, at)[0]
        end, at = at + (header & 0x0FFF) + 3, at + 2
        if not header & 0x8000:
            result += data[at:end]
            at = end
            continue
        start = len(result)
        while at < end:
            flags, at = data[at], at + 1
            for bit in range(8):
                if at >= end:
                    break
                if not flags >> bit & 1:
                    result.append(data[at])
                    at += 1
                    continue
                token = struct.unpack_from("<H", data, at)[0]
                at += 2
                bits = max((len(result) - start - 1).bit_length(), 4)
                offset = (token >> (16 - bits)) + 1
                for _ in range((token & (0xFFFF >> bits)) + 3):
                    result.append(result[-offset])
    return bytes(result)


def _record(number: int, data: bytes) -> bytes:
    return struct.pack("<HI", number, len(data)) + data


def _both(number: int, unicode_number: int, text: str) -> bytes:
    wide = struct.pack("<HI", unicode_number, len(text) * 2) + text.encode("utf-16-le")
    return _record(number, text.encode(CODE_PAGE)) + wide


def _dir(modules: list[Module]) -> bytes:
    word, long = (lambda n: struct.pack("<H", n)), (lambda n: struct.pack("<I", n))
    parts = [
        _record(0x01, long(1)),  # 32-bit Windows
        _record(0x02, long(0x409)),
        _record(0x14, long(0x409)),
        _record(0x03, word(1252)),
        _record(0x04, b"VBAProject"),
        _both(0x05, 0x40, ""),
        _record(0x06, b"") + struct.pack("<HI", 0x3D, 0),
        _record(0x07, long(0)),
        _record(0x08, long(0)),
        struct.pack("<HIIH", 0x09, 4, 1, 1),  # the size says 4, but 6 bytes follow
        _both(0x0C, 0x3C, ""),
        _both(0x16, 0x3E, "stdole"),
        _record(0x0D, _record(0, OLE_AUTOMATION.encode())[2:] + long(0) + word(0)),
        _record(0x0F, word(len(modules))),
        _record(0x13, word(0xFFFF)),
    ]
    for module in modules:
        parts += [
            _record(0x19, module.name.encode(CODE_PAGE)),
            _record(0x47, module.name.encode("utf-16-le")),
            _both(0x1A, 0x32, module.name),
            _both(0x1C, 0x48, ""),
            _record(0x31, long(0)),  # no compiled code before the text
            _record(0x1E, long(0)),
            _record(0x2C, word(0xFFFF)),
            _record(0x21 if module.kind == "standard" else 0x22, b""),
            _record(0x2B, b""),
        ]
    return b"".join(parts) + _record(0x10, b"")


def _encrypt(data: bytes, seed: int) -> str:
    """Encode a protection field of the PROJECT stream. The project has no password."""
    key = sum(PROJECT_ID.encode()) & 0xFF
    version, project = seed ^ 2, seed ^ key
    result = bytearray([seed, version, project])
    plain, last, before = key, project, version
    payload = bytes((seed & 6) // 2) + struct.pack("<I", len(data)) + data
    for value in payload:
        code = value ^ ((before + plain) & 0xFF)
        result.append(code)
        before, last, plain = last, code, value
    return result.hex().upper()


def _project(modules: list[Module]) -> str:
    lines = [f'ID="{PROJECT_ID}"']
    for module in modules:
        if module.kind == "standard":
            lines.append(f"Module={module.name}")
        else:
            lines.append(f"Document={module.name}/&H00000000")
    lines += [
        'Name="VBAProject"',
        'HelpContextID="0"',
        'VersionCompatible32="393222000"',
        f'CMG="{_encrypt(bytes(4), 0x10)}"',
        f'DPB="{_encrypt(bytes(1), 0x20)}"',
        f'GC="{_encrypt(bytes([0xFF]), 0x30)}"',
        "",
        "[Host Extender Info]",
        "&H00000001={3832D640-CF90-11CF-8E43-00A0C911005A};VBE;&H00000000",
        "",
    ]
    return "\r\n".join(lines)


def vba_project(modules: list[Module]) -> bytes:
    """Return `vbaProject.bin`."""
    streams: Tree = {module.name: compress(module.source().encode(CODE_PAGE)) for module in modules}
    streams |= {
        "dir": compress(_dir(modules)),
        "_VBA_PROJECT": bytes.fromhex("CC61FFFF000100"),
    }
    return compound_file({"VBA": streams, "PROJECT": _project(modules).encode(CODE_PAGE)})
