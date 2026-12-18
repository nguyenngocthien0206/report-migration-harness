"""Table definitions, read from the T-SQL of the legacy servers."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import sqlglot
from sqlglot import exp

from harness.errors import ConfigError

DATABASES = ("SalesDB", "BssDB", "MktDB")
SOURCES = Path("inventory/sources/sqlserver")
# Folders in the order in which the objects can be created.
KINDS = ("tables", "functions", "views", "procedures")


@dataclass(frozen=True, slots=True)
class TableDefinition:
    """One legacy table."""

    name: str
    columns: tuple[str, ...]
    tsql: str
    duckdb: str
    has_unicode: bool


def objects(root: Path, database: str, kind: str) -> list[Path]:
    """Return the definition files of one kind, in a stable order."""
    return sorted((root / SOURCES / database / kind).glob("dbo.*.sql"))


def tables(root: Path, database: str) -> list[TableDefinition]:
    """Read every table of a database."""
    files = objects(root, database, "tables")
    if not files:
        raise ConfigError(f"No table definitions in {root / SOURCES / database}.")
    return [_table(path.read_text(encoding="utf-8")) for path in files]


def _table(text: str) -> TableDefinition:
    create = sqlglot.parse_one(text, dialect="tsql")
    name = create.find_all(exp.Table)
    has_unicode = any(kind.this == exp.DType.NVARCHAR for kind in create.find_all(exp.DataType))
    for key in list(create.find_all(exp.Ordered)):
        key.replace(key.this)  # DuckDB takes no sort order in a primary key
    for kind in list(create.find_all(exp.DataType)):
        if kind.this == exp.DType.BIT:
            kind.replace(exp.DataType.build("boolean"))  # BIT is a bit string in DuckDB
        elif kind.this in (exp.DType.DATETIME, exp.DType.DATETIME2):
            kind.replace(exp.DataType.build("timestamp"))
    columns = tuple(column.name for column in create.find_all(exp.ColumnDef))
    return TableDefinition(
        next(name).name, columns, text, create.sql(dialect="duckdb"), has_unicode
    )


def as_text(value: Any) -> str:
    """Write a value for a CSV file that DuckDB and SQL Server read alike. Null is empty."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ", timespec="milliseconds" if value.microsecond else "seconds")
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)
