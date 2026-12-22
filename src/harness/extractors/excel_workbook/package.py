"""Tell what kind of workbook a file is, and refuse what the harness does not read (D-040).

Sources: OOXML package parts and content types, MS-CFB, MS-XLS (records and FilePass) and
MS-OFFCRYPTO (encrypted packages), listed in `docs/REFERENCES.md`.
"""

from __future__ import annotations

import datetime as dt
import pyexpat
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import olefile

from harness.errors import ConfigError, InfrastructureError

ZIP = b"PK\x03\x04"
CFB = bytes.fromhex("D0CF11E0A1B11AE1")
TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
MACRO_WORKBOOK = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
BINARY_WORKBOOK = "xl/workbook.bin"
BINARY_TYPES = (
    "application/vnd.ms-excel.main",  # MS-XLSB
    "application/vnd.ms-excel.sheet.binary.macroEnabled.main",  # what Excel writes (PRONOM)
)
FILEPASS = 0x002F
EOF = 0x000A
PART_LIMIT = 256 * 1024 * 1024  # bytes of one part once unpacked; more is not a real workbook
SAFE_EXPAT = (2, 4, 1)  # from this version expat refuses entity expansion attacks


def part(archive: zipfile.ZipFile, name: str) -> bytes:
    """Return one part of a package, refusing one that unpacks to more than `PART_LIMIT`."""
    if archive.getinfo(name).file_size > PART_LIMIT:
        raise ConfigError(f"The part `{name}` is larger than {PART_LIMIT} bytes once unpacked.")
    return archive.read(name)


def parse_xml(data: bytes) -> ElementTree.Element:
    """Parse an XML part of a workbook.

    ElementTree never loads external entities, and expat 2.4.1 or later refuses the entity
    expansion attacks (Python docs, "XML vulnerabilities"), so the parser is safe for files from
    the legacy estate; older expat is refused.
    """
    if pyexpat.version_info < SAFE_EXPAT:
        raise InfrastructureError(
            f"expat {pyexpat.EXPAT_VERSION} is too old to read workbooks safely; 2.4.1 is needed."
        )
    return ElementTree.fromstring(data)  # noqa: S314  # safe with this expat, see above


@dataclass(frozen=True, slots=True)
class Package:
    """A workbook file that the harness can read. `format` is what the bytes are."""

    path: Path
    format: str  # xlsx, xlsm or xls


def content_types(archive: zipfile.ZipFile) -> dict[str, str]:
    """Return the content type of every part named in `[Content_Types].xml`, by part name."""
    try:
        root = parse_xml(part(archive, "[Content_Types].xml"))
    except (KeyError, ElementTree.ParseError):
        return {}
    return {
        str(item.get("PartName", "")).lstrip("/"): str(item.get("ContentType", ""))
        for item in root.iter(f"{TYPES}Override")
    }


def open_package(path: Path) -> Package:
    """Return the kind of the workbook, or refuse it with the reason."""
    try:
        with path.open("rb") as file:
            head = file.read(8)
    except OSError as error:
        raise ConfigError(f"{path.name}: cannot be read ({error.strerror}).") from error
    if head.startswith(ZIP):
        return Package(path, _zip_format(path))
    if head == CFB:
        return Package(path, _compound_format(path))
    raise ConfigError(f"{path.name}: not an Excel workbook (neither an Open XML nor a BIFF8 file).")


def _zip_format(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            types = content_types(archive)
    except zipfile.BadZipFile as error:
        raise ConfigError(f"{path.name}: the Open XML package is damaged ({error}).") from error
    if BINARY_WORKBOOK in names or any(kind in BINARY_TYPES for kind in types.values()):
        raise ConfigError(
            f"{path.name}: binary workbooks (`.xlsb`) are not read (D-040). "
            "Save it as `.xlsx` or `.xlsm` in Excel and scan again."
        )
    if "xl/workbook.xml" not in names:
        raise ConfigError(f"{path.name}: an Open XML package without `xl/workbook.xml`.")
    return "xlsm" if types.get("xl/workbook.xml") == MACRO_WORKBOOK else "xlsx"


def _compound_format(path: Path) -> str:
    try:
        with olefile.OleFileIO(str(path)) as ole:
            if ole.exists("EncryptionInfo") or ole.exists("EncryptedPackage"):
                raise ConfigError(_protected(path))
            if not ole.exists("Workbook"):
                raise ConfigError(
                    f"{path.name}: a compound file without a BIFF8 `Workbook` stream "
                    "(older Excel versions are not read)."
                )
            stream = ole.openstream("Workbook").read()
    except ConfigError:
        raise
    except Exception as error:  # olefile raises many kinds of error on a damaged file
        raise ConfigError(f"{path.name}: the compound file is damaged ({error}).") from error
    if _has_filepass(stream):
        raise ConfigError(_protected(path))
    return "xls"


def _protected(path: Path) -> str:
    return (
        f"{path.name}: the workbook is protected by a password, so it is not read (D-040). "
        "Ask the owner for a copy without the password."
    )


def _has_filepass(stream: bytes) -> bool:
    """Tell whether the globals substream holds a FilePass record (MS-XLS 2.4.117)."""
    at = 0
    while at + 4 <= len(stream):
        kind, size = struct.unpack_from("<HH", stream, at)
        if kind == FILEPASS:
            return True
        if kind == EOF:
            return False
        at += 4 + size
    return False


CORE = "docProps/core.xml"
MODIFIED = "{http://purl.org/dc/terms/}modified"


def modified_on(path: Path) -> dt.date | None:
    """Return `dcterms:modified` of an Open XML package, if it says (ECMA-376 Part 2, 11).

    openpyxl puts the time of reading in place of a missing date, so the part is read here.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            if CORE not in archive.namelist():
                return None
            found = parse_xml(part(archive, CORE)).find(MODIFIED)
    except Exception:  # a damaged part says nothing about the date
        return None
    text = (found.text or "").strip() if found is not None else ""
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).date() if text else None
    except ValueError:
        return None


def saved_on(path: Path) -> dt.date | None:
    """Return the day a `.xls` file was last saved, from its summary information, if it says."""
    try:
        with olefile.OleFileIO(str(path)) as ole:
            saved = ole.get_metadata().last_saved_time
    except Exception:  # olefile raises many kinds of error on a damaged file
        return None
    return saved.date() if isinstance(saved, dt.datetime) else None
