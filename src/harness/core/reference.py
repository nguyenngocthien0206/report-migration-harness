"""The reference engine: its name, its files below `.local/`, and how names are quoted there."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.core.connect import open_database

LOCAL = ".local/"
PLATFORM = "duckdb"


def open_target(root: Path, database: str, *, read_only: bool = True) -> Any:
    """Open a DuckDB file of the project through the connector."""
    return open_database(PLATFORM, f"duckdb:///{root / database}", PLATFORM, read_only=read_only)


def quote(name: str) -> str:
    """Return a name in double quotes."""
    return '"' + name.replace('"', '""') + '"'


def relation(schema: str, name: str) -> str:
    """Return `schema.name`, both quoted."""
    return f"{quote(schema)}.{quote(name)}"
