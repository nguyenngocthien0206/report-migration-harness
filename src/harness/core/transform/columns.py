"""The columns of an output contract, with their types on the platform."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from harness.core.ingestion.job import read_typemap
from harness.core.ingestion.types import ColumnKind, parse_type, physical_type
from harness.core.project import Project, find
from harness.core.transform.models import OutputColumn
from harness.errors import ConfigError

KINDS: tuple[str, ...] = ColumnKind.__value__.__args__


def output_columns(
    project: Project, owner: str, contract: Mapping[str, Any], platform: str
) -> Iterator[OutputColumn]:
    """Yield the columns of a contract. `owner` is the artifact that errors name."""
    typemap = read_typemap(project, platform)
    tables = contract.get("schema") or []
    if not tables:
        raise ConfigError(f"{owner}: the contract `{contract.get('id')}` declares no columns.")
    for _, item in find(tables[0], "properties.*"):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        logical = str(item.get("logicalType"))
        if logical not in KINDS:
            raise ConfigError(
                f"{owner}: `{item['name']}` is of type {logical}, which transforms cannot build."
            )
        declared = parse_type(str(item.get("physicalType") or ""))
        number = declared is not None and declared.kind == "number" and logical == "number"
        precision = declared.precision if number and declared else None
        scale = declared.scale if number and declared else None
        text, _, _ = physical_type(typemap, logical, precision, scale)  # type: ignore[arg-type]
        yield OutputColumn(
            name=str(item["name"]),
            kind=logical,  # type: ignore[arg-type]
            type=text,
            nullable=not item.get("required", False),
        )


def database_of(server: Mapping[str, Any] | None, platform: str) -> str:
    """Return the database of a contract's server, else the target of the reference engine."""
    if server and (server.get("database") or server.get("catalog")):
        return str(server.get("database") or server.get("catalog"))
    return ".local/target.duckdb" if platform == "duckdb" else ""
