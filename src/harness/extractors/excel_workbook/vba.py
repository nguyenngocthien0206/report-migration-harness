"""Detect VBA in a workbook, and read the module text that a person exported (D-049).

The code inside a VBA project is never read, decompressed or run: the harness only tells that a
project is there. When it cannot rule one out, it says there is one (SPEC 5.4.1).
"""

from __future__ import annotations

import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import olefile

from harness.core.oracle import file_digest
from harness.errors import HarnessError
from harness.extractors.excel_workbook.package import CFB, ZIP, content_types, parse_xml, part

VBA_TYPES = (
    "application/vnd.ms-office.vbaProject",
    "application/vnd.ms-office.vbaProjectSignature",
    "application/vnd.ms-office.vbaProjectSignatureAgile",
)
VBA_RELATION = "http://schemas.microsoft.com/office/2006/relationships/vbaProject"
MACRO_SHEETS = (
    "application/vnd.ms-excel.macrosheet+xml",
    "application/vnd.ms-excel.intlmacrosheet+xml",
)
OB_PROJ, BOUND_SHEET, EOF = 0x00D3, 0x0085, 0x000A  # MS-XLS 2.4.189, 2.4.28
MACRO_SHEET_TYPES = (0x01, 0x06)  # BoundSheet8.dt: XLM macro sheet, VBA module
RELATIONS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
EXPORTS = (".bas", ".cls", ".frm")


@dataclass(frozen=True, slots=True)
class Detection:
    """Whether the workbook contains VBA, and why the harness says so."""

    detected: bool
    reason: str


def detect_vba(path: Path) -> bool:
    """Tell whether the workbook contains VBA; true when it cannot be ruled out."""
    return detect(path).detected


def detect(path: Path) -> Detection:
    """Return whether the workbook contains VBA, with the reason."""
    try:
        with path.open("rb") as file:
            head = file.read(8)
    except OSError:
        return Detection(True, "the file cannot be read, so VBA cannot be ruled out")
    if head.startswith(ZIP):
        return _in_package(path)
    if head == CFB:
        return _in_compound_file(path)
    return Detection(True, "the format is unknown, so VBA cannot be ruled out")


def _in_package(path: Path) -> Detection:
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            types = content_types(archive)
            targets = [
                relation.get("Target", "")
                for name in names
                if name.endswith(".rels")
                for relation in parse_xml(part(archive, name)).iter(f"{RELATIONS}Relationship")
                if relation.get("Type") == VBA_RELATION
            ]
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, OSError, HarnessError):
        return Detection(True, "the package is damaged, so VBA cannot be ruled out")
    if any(kind in VBA_TYPES for kind in types.values()) or targets:
        return Detection(True, "the package has a VBA project part")
    if any(name.lower().endswith(("vbaproject.bin", "vbaprojectsignature.bin")) for name in names):
        return Detection(True, "the package has a `vbaProject.bin` part")
    if any(kind in MACRO_SHEETS for kind in types.values()):
        return Detection(True, "the package has a macro sheet, so code cannot be ruled out")
    if any(name.startswith("xl/embeddings/") for name in names):
        return Detection(True, "the package embeds other files, so VBA cannot be ruled out")
    return Detection(False, "the package has no VBA project part")


def _in_compound_file(path: Path) -> Detection:
    try:
        with olefile.OleFileIO(str(path)) as ole:
            entries = ole.listdir(streams=True, storages=True)
            stream = ole.openstream("Workbook").read() if ole.exists("Workbook") else b""
    except OSError:
        return Detection(True, "the compound file is damaged, so VBA cannot be ruled out")
    names = {part.upper() for entry in entries for part in entry}
    if "_VBA_PROJECT_CUR" in names:
        return Detection(True, "the file has a `_VBA_PROJECT_CUR` storage")
    if {"VBA", "_VBA_PROJECT", "PROJECT"} & names:
        return Detection(True, "the file has VBA project streams")
    if "ENCRYPTEDPACKAGE" in names:
        return Detection(True, "the package is encrypted, so VBA cannot be ruled out")
    if not stream:
        return Detection(True, "the file has no `Workbook` stream, so VBA cannot be ruled out")
    found = _globals(stream)
    if found is not None:
        return Detection(True, found)
    if any(name.startswith("MBD") for name in names):
        return Detection(True, "the file embeds other documents, so VBA cannot be ruled out")
    return Detection(False, "the file has no VBA project storage")


def _globals(stream: bytes) -> str | None:
    """Return why the globals substream says the workbook has code (MS-XLS 2.4.189, 2.4.28)."""
    at = 0
    while at + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, at)
        body = stream[at + 4 : at + 4 + size]
        if kind == OB_PROJ:
            return "the workbook has an `ObProj` record: it has a VBA project"
        if kind == BOUND_SHEET and len(body) >= 6 and body[5] in MACRO_SHEET_TYPES:
            return "a sheet is a macro sheet or a VBA module"
        if kind == EOF:
            return None
        at += 4 + size
    return "the globals substream ends early, so VBA cannot be ruled out"


def export_folder(workbook: Path) -> Path:
    """Return where a person puts the exported module text: `<workbook file name>.vba/`."""
    return workbook.with_name(f"{workbook.name}.vba")


def exports_of(workbook: Path, root: Path) -> list[dict[str, Any]]:
    """Return the exported module files with their hash, sorted by path."""
    folder = export_folder(workbook)
    if not folder.is_dir():
        return []
    return [
        {"path": file.relative_to(root).as_posix(), "sha256": file_digest(file)}
        for file in sorted(folder.iterdir())
        if file.is_file() and file.suffix.lower() in EXPORTS
    ]


_NAME = re.compile(r'^\s*Attribute\s+VB_Name\s*=\s*"([^"]+)"', re.I | re.M)
_START = re.compile(
    r"^\s*(?:(?:Public|Private|Friend)\s+)?(?:Static\s+)?"
    r"(Sub|Function|Property\s+(?:Get|Let|Set))\s+(\w+)",
    re.I,
)
_END = re.compile(r"^\s*End\s+(Sub|Function|Property)\b", re.I)
_IF = re.compile(r"^\s*If\s+(.+?)\s+Then\s*$", re.I)
_END_IF = re.compile(r"^\s*End\s+If\b", re.I)
_OPERATION = re.compile(
    r"\.(Delete|RemoveDuplicates|Clear|ClearContents|Copy|PasteSpecial|AutoFilter|Sort|Insert"
    r"|RefreshTable|RefreshAll|Refresh)\b",
    re.I,
)
_WRITE = re.compile(r"^(?:Set\s+)?[\w.()\", ]+\.(Value|Value2|Formula|FormulaR1C1)\s*=", re.I)
_CONTROL = re.compile(r"^(If|ElseIf|Else|Do|Loop|While|Wend|For|Next|Select|Case)\b", re.I)
_EXTERNAL = re.compile(
    r"ADODB\.|Workbooks\.Open|QueryTables\.Add|CreateObject\s*\(|Provider\s*=|Driver\s*=|"
    r"\bShell\b|\bKill\b|SaveAs|\.Send\b",
    re.I,
)


def read_export(text: str) -> dict[str, Any]:
    """Read one exported module: its procedures, what they change, and what they reach.

    Each operation names its procedure, its line in the export and the condition it runs
    under, such as `XoaCuaHangDong (line 20): wsReport.Rows(i).Delete when ... = "CLOSED"`.
    """
    found = _NAME.search(text)
    procedures: list[str] = []
    operations: list[str] = []
    external: list[str] = []
    current = ""
    conditions: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        code = _code(line)
        if not code:
            continue
        if start := _START.match(code):
            current = start[2]
            procedures.append(current)
            conditions = []
        elif _END.match(code):
            current, conditions = "", []
        elif condition := _IF.match(code):
            conditions.append(condition[1])
        elif _END_IF.match(code) and conditions:
            conditions.pop()
        place = f"{current or '(module)'} (line {number})"
        if not _CONTROL.match(code) and (_OPERATION.search(code) or _WRITE.match(code)):
            when = f" when {' and '.join(conditions)}" if conditions else ""
            operations.append(f"{place}: {code}{when}")
        if _EXTERNAL.search(code):
            external.append(f"{place}: {code}")
    return {
        "module": found[1] if found else "",
        "procedures": procedures,
        "operations": operations,
        "external_connections": external,
    }


def _code(line: str) -> str:
    """Return the statement without its comment and outer spaces."""
    text, quoted = [], False
    for character in line:
        if character == '"':
            quoted = not quoted
        elif character == "'" and not quoted:
            break
        text.append(character)
    return "".join(text).strip()
