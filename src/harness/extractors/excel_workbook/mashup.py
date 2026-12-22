"""Read Power Query M from the DataMashup part of a workbook (MS-QDEFF), and split its steps.

The query is text to read: nothing here evaluates M. Format facts: `docs/REFERENCES.md`,
"Power Query (MS-QDEFF)".
"""

from __future__ import annotations

import base64
import io
import re
import struct
import zipfile
from typing import Any
from xml.etree import ElementTree

from harness.errors import ConfigError
from harness.extractors.excel_workbook.package import parse_xml, part

MASHUP = "{http://schemas.microsoft.com/DataMashup}DataMashup"
SECTION = "Formulas/Section1.m"
_MEMBER = re.compile(r'\bshared\s+(#"(?:[^"]|"")*"|[A-Za-z_][\w.]*)\s*=', re.S)
_ACCESS = re.compile(
    r"^\s*(Sql|Odbc|OleDb|Oracle|Excel|Csv|Web|File|Folder|SharePoint|OData|Json|Xml)\.\w+\s*\(",
    re.I,
)
_NAVIGATION = re.compile(r"^\s*#?\"?[\w ]+\"?\s*\{\[.*\]\}(\[\w+\])?\s*$", re.S)
_SHIFT = re.compile(
    r"#duration\s*\(\s*-?\d+\s*,\s*-?[1-9]\d*\s*,|DateTimeZone\.(SwitchZone|ToLocal|ToUtc|"
    r"RemoveZone)|DateTime\.AddZone|\+\s*#duration|-\s*#duration",
    re.I,
)
_KINDS = (
    ("merge", re.compile(r"\bTable\.(NestedJoin|Join|FuzzyNestedJoin|FuzzyJoin)\s*\(")),
    ("filter", re.compile(r"\bTable\.(SelectRows|RemoveRows|Distinct|FirstN|Skip)\s*\(")),
    ("type_change", re.compile(r"\bTable\.TransformColumnTypes\s*\(")),
    ("added_column", re.compile(r"\bTable\.(AddColumn|DuplicateColumn)\s*\(")),
)


def queries_in(archive: zipfile.ZipFile, damaged: list[str] | None = None) -> dict[str, str]:
    """Return the M text of every query in the workbook, by name, from its custom XML part.

    A part that cannot be read is added to `damaged`, so that a person reviews the workbook.
    """
    lost = [] if damaged is None else damaged
    for name in sorted(archive.namelist()):
        if not (name.startswith("customXml/") and name.endswith(".xml")):
            continue
        try:
            root = parse_xml(part(archive, name))
        except (ElementTree.ParseError, ConfigError):
            lost.append(name)
            continue
        if root.tag == MASHUP and root.text:
            section = read_section(root.text)
            if section is None:
                lost.append(name)
                return {}
            return members(section)
    return {}


def read_section(text: str) -> str | None:
    """Return `Section1.m` from the base64 text of a DataMashup element (MS-QDEFF 2.2, 2.3).

    None when the package inside cannot be read.
    """
    try:
        data = base64.b64decode(text.strip())
        _, size = struct.unpack_from("<II", data, 0)
        with zipfile.ZipFile(io.BytesIO(data[8 : 8 + size])) as package:
            return part(package, SECTION).decode("utf-8-sig")
    except Exception:  # a damaged inner package raises many kinds of error (zlib, zip, struct)
        return None


def members(section: str) -> dict[str, str]:
    """Return the shared members of a section document, by name."""
    found: dict[str, str] = {}
    starts = list(_MEMBER.finditer(section))
    for number, start in enumerate(starts):
        end = starts[number + 1].start() if number + 1 < len(starts) else len(section)
        body = section[start.end() : end].strip()
        name = start[1]
        if name.startswith('#"'):
            name = name[2:-1].replace('""', '"')
        found[name] = body.removesuffix(";").strip().replace("\r\n", "\n")
    return found


def _split_top(text: str, separator: str) -> list[str]:
    """Split on a separator outside strings, quoted names, brackets and comments."""
    parts, depth, start, at = [], 0, 0, 0
    while at < len(text):
        character = text[at]
        if character == '"':
            at = _string_end(text, at)
        elif text.startswith("//", at):
            at = text.find("\n", at) if "\n" in text[at:] else len(text)
        elif text.startswith("/*", at):
            at = text.find("*/", at) + 1 if "*/" in text[at:] else len(text)
        elif character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
        elif character == separator and depth == 0:
            parts.append(text[start:at])
            start = at + 1
        at += 1
    parts.append(text[start:])
    return parts


def _string_end(text: str, at: int) -> int:
    at += 1
    while at < len(text):
        if text[at] == '"':
            if text.startswith('""', at):
                at += 2
                continue
            return at
        at += 1
    return at


def _let_body(expression: str) -> str | None:
    """Return the bindings of a `let ... in ...` expression, or None."""
    match = re.match(r"^\s*let\b", expression)
    if not match:
        return None
    words = list(re.finditer(r"\b(let|in)\b", expression))
    depth = 0
    for word in words:
        if _inside_string(expression, word.start()):
            continue
        depth += 1 if word[1] == "let" else -1
        if depth == 0:
            return expression[match.end() : word.start()]
    return None


def _inside_string(text: str, position: int) -> bool:
    at = 0
    while at < position:
        if text[at] == '"':
            end = _string_end(text, at)
            if end >= position:
                return True
            at = end
        at += 1
    return False


def kind_of(expression: str) -> str | None:
    """Return the transformation a step makes; None for reading the source."""
    if _ACCESS.match(expression) or _NAVIGATION.match(expression):
        return None
    if _SHIFT.search(expression):
        return "timezone_shift"
    for kind, pattern in _KINDS:
        if pattern.search(expression):
            return kind
    return "other"


def split_steps(m_text: str) -> list[dict[str, Any]]:
    """Return the steps of the `let` of a query, each with the transformation it makes."""
    body = _let_body(m_text)
    if body is None:
        return [{"name": "(query)", "text": " ".join(m_text.split()), "transformation": "other"}]
    steps = []
    for binding in _split_top(body, ","):
        name, _, expression = binding.partition("=")
        if not expression.strip():
            continue
        name = name.strip()
        if name.startswith('#"'):
            name = name[2:-1].replace('""', '"')
        text = " ".join(expression.split())
        steps.append({"name": name, "text": text, "transformation": kind_of(text)})
    return steps
