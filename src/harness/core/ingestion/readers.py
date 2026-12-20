"""Reads records from files. Values stay as written; `values` gives them their type.

Only the standard library, like `values`: the `dlt` binding copies this module into its pipeline.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Iterator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any


class FileProblem(ValueError):
    """A file that cannot be read as it should."""


def file_checksum(content: bytes) -> str:
    """Return the SHA-256 of a file."""
    return hashlib.sha256(content).hexdigest()


def read_records(
    content: bytes,
    file_format: str,
    *,
    delimiter: str = ",",
    encoding: str = "utf-8",
    header: Sequence[str] | None = None,
) -> tuple[list[str], Iterator[tuple[int, dict[str, Any]]]]:
    """Return the field names of a file and its records with their line numbers.

    `header` gives the names when the file has none. JSON records have numbers instead of lines.
    """
    try:
        # A byte order mark is no part of the first name.
        text = content.decode("utf-8-sig" if encoding.lower() in ("utf-8", "utf8") else encoding)
    except (UnicodeDecodeError, LookupError):
        raise FileProblem(f"it is no {encoding} text") from None
    if file_format == "csv":
        return _csv(text, delimiter, header)
    return _json(text, lines=file_format == "jsonl")


def _csv(
    text: str, delimiter: str, header: Sequence[str] | None
) -> tuple[list[str], Iterator[tuple[int, dict[str, Any]]]]:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    names = list(header) if header is not None else next(reader, [])
    if len(set(names)) != len(names) or "" in names:
        raise FileProblem("its header has an empty or repeated name")

    def records() -> Iterator[tuple[int, dict[str, Any]]]:
        try:
            for row in reader:
                if not row:
                    continue
                if len(row) != len(names):
                    raise FileProblem(
                        f"line {reader.line_num} has {len(row)} fields instead of {len(names)}"
                    )
                # A CSV file cannot tell an empty text from a missing one, so both are null.
                yield reader.line_num, {n: v or None for n, v in zip(names, row, strict=True)}
        except csv.Error as error:
            raise FileProblem(f"line {reader.line_num}: {error}") from None

    return names, records()


def parse_json_exactly(text: str | bytes) -> Any:
    """Read JSON without turning decimals into floats."""

    def refuse(name: str) -> None:
        raise ValueError(f"{name} is no JSON number")

    return json.loads(text, parse_float=Decimal, parse_constant=refuse)


def _json(text: str, lines: bool) -> tuple[list[str], Iterator[tuple[int, dict[str, Any]]]]:
    number, records = 0, []
    try:
        if lines:
            for number, line in enumerate(text.split("\n"), 1):
                if line.strip():
                    records.append((number, parse_json_exactly(line)))
        else:
            data = parse_json_exactly(text) if text.strip() else []
            records = list(enumerate(data if isinstance(data, list) else [None], 1))
    except (ValueError, RecursionError):
        raise FileProblem(f"line {number} is no JSON" if lines else "it is no JSON") from None
    names: dict[str, None] = {}
    for number, record in records:
        if not isinstance(record, dict):
            raise FileProblem(f"record {number} is no object; expected a list of objects")
        names.update(dict.fromkeys(record))
    return list(names), iter(records)


def matching_files(folder: Path, pattern: str) -> list[Path]:
    """Return the files of a folder that match, sorted by name. Nothing outside the folder."""
    root = folder.resolve()
    return sorted(
        path
        for path in folder.glob(pattern)
        if path.is_file() and path.resolve().is_relative_to(root)
    )
