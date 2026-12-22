"""Answers that are files: a hashed `snapshot`, or data found in a workbook (SPEC 6.6)."""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from harness.errors import CheckFailedError, ConfigError

# Reads the cached values of a range: (workbook file, sheet, range) -> rows of cells.
type RangeReader = Callable[[Path, str, str], list[list[Any]]]


def inside(folder: Path, relative: str, field: str) -> Path:
    """Return a file below the migration folder, or explain why it is not one."""
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ConfigError(f"`{field}` = `{relative}` is outside the migration folder.")
    if not path.is_file():
        raise ConfigError(f"`{field}` = `{relative}` does not exist.")
    return path


def read_snapshot(path: Path, sha256: str, label: str) -> tuple[list[str], list[list[str]]]:
    """Return the header and rows of a snapshot whose hash is the recorded one."""
    content = path.read_bytes()
    found = hashlib.sha256(content).hexdigest()
    if found != sha256.removeprefix("sha256:"):
        raise CheckFailedError(
            f"{label}: the snapshot changed. `legacy.oracle.sha256` is {sha256}, "
            f"the file has {found}. A snapshot is an oracle: restore it, or ask the owner."
        )
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ConfigError(f"{label}: the snapshot is not UTF-8 text.") from error
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        raise ConfigError(f"{label}: the snapshot has no header.")
    return rows[0], rows[1:]


def check_header(found: Sequence[str], expected: Sequence[str], label: str) -> None:
    """The columns of a file answer are those of the result set, in its order."""
    if [name.strip().lower() for name in found] != [name.lower() for name in expected]:
        raise CheckFailedError(
            f"{label}: the columns are {', '.join(found)}, "
            f"but the result set has {', '.join(expected)}."
        )


def workbook_rows(
    read: RangeReader, path: Path, sheet: str, area: str, label: str
) -> tuple[list[str], list[list[Any]]]:
    """Return the header and the rows of a range. Rows without any value are left out."""
    cells = read(path, sheet, area)
    if not cells:
        raise ConfigError(f"{label}: `{sheet}!{area}` is empty.")
    header = ["" if value is None else str(value).strip() for value in cells[0]]
    rows = [row for row in cells[1:] if any(value not in (None, "") for value in row)]
    return header, rows
