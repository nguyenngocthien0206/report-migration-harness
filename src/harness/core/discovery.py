"""Drafts `sys.*` contracts from what a source looks like (SPEC 13, 30).

A draft holds facts only: names, types, keys and empty values. People and agents add the meaning. A
contract that exists is compared with the source and never changed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

from harness.core.artifacts.config import (
    ApiConnection,
    DatabaseConnection,
    FileConnection,
    ProjectConfig,
)
from harness.core.connect import database_address, open_database
from harness.core.ingestion.http import ApiReader
from harness.core.ingestion.models import ApiInput
from harness.core.ingestion.readers import FileProblem, matching_files, read_records
from harness.core.ingestion.samples import columns_of
from harness.core.ingestion.types import difference, parse_type
from harness.core.naming import snake
from harness.core.project import Project, find
from harness.core.registry import load
from harness.core.writing import to_yaml, write_text
from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import ColumnInfo, Connector, ParquetReader, QueryResult

FOLDER = "catalog/contracts/system"
NAME = re.compile(r"[a-z][a-z0-9_]*")
SAMPLE_FILES, SAMPLE_RECORDS = 20, 100_000
# Dialect of `harness.yaml` -> the default schema, and the ODCS server with what it has to have.
# The address is a secret, so host and port are only labels here.
DATABASES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "tsql": ("dbo", "sqlserver", ("host", "database", "schema")),
    "postgres": ("public", "postgres", ("host", "port", "database", "schema")),
    "duckdb": ("main", "duckdb", ("database", "schema")),
    "mysql": ("", "mysql", ("host", "port", "database")),
    "oracle": ("", "oracle", ("host", "port", "serviceName")),
}
PORTS = {"postgres": 5432, "mysql": 3306, "oracle": 1521}


@dataclass(frozen=True, slots=True)
class Request:
    """What the person asked for."""

    connection: str
    domain: str = ""
    schema: str = ""
    tables: tuple[str, ...] = ()
    lineage: str = ""
    pattern: str = ""
    endpoint: str = ""
    record_path: str = ""
    name: str = ""


@dataclass(frozen=True, slots=True)
class Found:
    """One object of the source."""

    name: str
    physical_name: str
    kind: str
    columns: Sequence[ColumnInfo]
    rows: int
    server: Mapping[str, Any]
    sampled: bool = False


@dataclass(frozen=True, slots=True)
class Draft:
    """A contract that was written."""

    contract: str
    path: str
    columns: int
    rows: int


@dataclass(frozen=True, slots=True)
class Known:
    """A contract that exists, and how the source differs from it."""

    contract: str
    path: str
    differences: list[str]


@dataclass(slots=True)
class Discovery:
    """The result of `harness discover`."""

    connection: str
    written: list[Draft] = field(default_factory=list)
    existing: list[Known] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def discover(
    project: Project, config: ProjectConfig, environ: Mapping[str, str], request: Request
) -> Discovery:
    """Look at a source, draft the contracts that are missing and compare the others."""
    connection = config.connections.get(request.connection)
    domain = request.domain or request.connection
    if not NAME.fullmatch(domain):
        raise ConfigError(f"The domain `{domain}` must be in snake_case.")
    result = Discovery(request.connection)
    resolver = load("secrets", config.secrets.binding)(environ)
    if isinstance(connection, DatabaseConnection):
        _refuse(request, "name", "pattern", "endpoint", "record_path")
        # Only the local demo file has an address in `harness.yaml`.
        local = (connection.default_url or "").startswith("duckdb:")
        secret = environ.get(connection.url_secret_ref)
        if not secret and not local:
            secret = resolver.resolve(connection.url_secret_ref)
        url = database_address(
            project.root,
            connection.url_secret_ref,
            connection.default_url,
            {connection.url_secret_ref: secret} if secret else {},
        )
        connector = open_database(request.connection, url, connection.dialect)
        try:
            found = _tables(project, connector, connection, request, result.warnings)
        finally:
            connector.close()
    elif isinstance(connection, FileConnection):
        _refuse(request, "schema", "tables", "lineage", "endpoint", "record_path")
        _need(request, "pattern", "name")
        ref = connection.location_secret_ref
        location = resolver.resolve(ref) if ref else connection.location
        found = [_files(project, request, str(location or ""), bool(ref))]
    elif isinstance(connection, ApiConnection):
        _refuse(request, "schema", "tables", "lineage", "pattern")
        _need(request, "endpoint", "name")
        found = [_api(connection, request, resolver)]
    else:
        raise ConfigError(
            f"harness.yaml has no connection `{request.connection}` that can be discovered. "
            f"Known: {', '.join(sorted(config.connections))}."
        )
    _record(project, domain, found, result)
    return result


def _need(request: Request, *names: str) -> None:
    for name in names:
        if not getattr(request, name):
            raise ConfigError(f"`{request.connection}` needs the option `--{name}`.")


def _refuse(request: Request, *names: str) -> None:
    for name in names:
        if getattr(request, name):
            option = {"lineage": "from-lineage"}.get(name, name.replace("_", "-"))
            raise ConfigError(f"`--{option}` does not fit the connection `{request.connection}`.")


def _tables(
    project: Project,
    connector: Connector,
    connection: DatabaseConnection,
    request: Request,
    warnings: list[str],
) -> list[Found]:
    default, kind, fields = DATABASES.get(connection.dialect, ("", "custom", ("database",)))
    schema = request.schema or default
    if not schema:
        raise ConfigError(f"`{request.connection}` needs the option `--schema`.")
    if request.tables and request.lineage:
        raise ConfigError("Give `--tables` or `--from-lineage`, not both.")
    wanted = [(schema, name) for name in request.tables]
    if request.lineage:
        wanted = _lineage(project, request, warnings)
    if not wanted:
        wanted = [(schema, name) for name in _base_tables(connector, schema)]
    if not wanted:
        raise ConfigError(f"The schema `{schema}` of `{request.connection}` has no tables.")
    existing: dict[str, dict[str, str]] = {}
    found = []
    for space, name in wanted:
        if space not in existing:
            existing[space] = {item.lower(): item for item in connector.list_relations(space)}
        table = existing[space].get(name.lower())
        if table is None:
            raise ConfigError(f"`{request.connection}` has no table {space}.{name}.")
        labels = {"schema": space, "port": PORTS.get(kind)}
        server = {"type": kind, **{key: labels.get(key, request.connection) for key in fields}}
        columns = list(connector.describe(space, table))
        count = _count(connector, connection.dialect, space, table)
        found.append(Found(table, f"{space}.{table}", "table", columns, count, server))
    return found


def _base_tables(connector: Connector, schema: str) -> list[str]:
    """Return the tables without the views. A database without this ANSI view lists both."""
    sql = (
        "select table_name from information_schema.tables"
        " where table_schema = :s and table_type = 'BASE TABLE' order by table_name"
    )
    try:
        return [str(row[0]) for batch in connector.stream(sql, {"s": schema}) for row in batch]
    except InfrastructureError:
        return list(connector.list_relations(schema))


def _count(connector: Connector, dialect: str, schema: str, table: str) -> int:
    mark = "`" if dialect == "mysql" else '"'
    name = ".".join(f"{mark}{part.replace(mark, mark * 2)}{mark}" for part in (schema, table))
    found: QueryResult = connector.query(f"select count(*) from {name}", max_rows=1)  # noqa: S608
    return int(found.rows[0][0])


def _lineage(project: Project, request: Request, warnings: list[str]) -> list[tuple[str, str]]:
    """Return the tables of this connection that a legacy report reads."""
    bundle = next(
        (
            item
            for path, item in project.artifacts.items()
            if path.endswith("/legacy/bundle.yaml")
            and path.split("/")[1].startswith(f"{request.lineage}-")
        ),
        None,
    )
    if bundle is None:
        raise ConfigError(f"`{request.lineage}` has no bundle. Run: harness extract")
    source = bundle.data["object"]
    home = source["database"].lower() if source["server_hint"] == request.connection else None
    found, elsewhere = [], []
    for text in bundle.data["lineage"]["reads"]:
        parts = str(text).split(".")
        database = parts[0].lower() if len(parts) > 2 else home
        # Without a hint, the database has to have the name of the connection.
        if database == (home or request.connection.lower()) and len(parts) > 1:
            found.append((parts[-2], parts[-1]))
        else:
            elsewhere.append(str(text))
    if elsewhere:
        warnings.append(f"Not in `{request.connection}`: {', '.join(elsewhere)}.")
    if not found:
        raise ConfigError(f"`{request.lineage}` reads nothing from `{request.connection}`.")
    return found


def _files(project: Project, request: Request, location: str, secret: bool) -> Found:
    folder = project.root / location
    if "://" in location:
        raise ConfigError(f"`{request.connection}`: only local folders can be discovered.")
    if not folder.is_dir():
        raise InfrastructureError(f"Connection `{request.connection}`: the folder does not exist.")
    paths = matching_files(folder, request.pattern)
    if not paths:
        raise CheckFailedError(f"`{request.connection}` has no file `{request.pattern}`.")
    kinds = {path.suffix.lower().removeprefix(".") for path in paths}
    if len(kinds) != 1 or not kinds <= {"csv", "json", "jsonl", "parquet"}:
        raise ConfigError("The files must be all csv, json, jsonl or parquet.")
    (kind,) = kinds
    # The newest names show the structure of today.
    paths = paths[-SAMPLE_FILES:]
    if kind == "parquet":
        reader: ParquetReader = load("connectors", "duckdb")
        columns, records = reader.read_parquet(paths[-1])
        count = sum(1 for _ in records)
    else:
        rows: list[Mapping[str, Any]] = []
        for path in paths:
            try:
                names, numbered = read_records(path.read_bytes(), kind)
                rows += [dict.fromkeys(names) | record for _, record in numbered]
            except FileProblem as error:
                raise CheckFailedError(f"{path.name} cannot be read: {error}.") from None
        columns, count = columns_of(islice(rows, SAMPLE_RECORDS), texts=kind == "csv"), len(rows)
    place = request.connection if secret else location.rstrip("/")
    server = {"type": "local", "path": f"{place}/{request.pattern}", "format": kind}
    return Found(request.name, request.pattern, "file", columns, count, server, sampled=True)


def _api(connection: ApiConnection, request: Request, resolver: Any) -> Found:
    """Read the first page. How to ask for the next one stands in the ingestion spec."""
    ref, token = connection.base_url_secret_ref, connection.auth_secret_ref
    address = resolver.resolve(ref) if ref else connection.base_url
    if not address:
        raise ConfigError(f"The connection `{request.connection}` has no address.")
    source = ApiInput(
        base_url=None, endpoint=request.endpoint, record_path=request.record_path or None
    )
    reader = ApiReader(source, address, resolver.resolve(token) if token else None)
    page = next(reader.pages(), [])
    shown = f"urn:harness:connection:{request.connection}" if ref else address.rstrip("/")
    server = {"type": "api", "location": f"{shown}/{request.endpoint.strip('/')}"}
    columns = columns_of(page, texts=False)
    return Found(
        request.name, request.endpoint, "endpoint", columns, len(page), server, sampled=True
    )


def _record(project: Project, domain: str, found: list[Found], result: Discovery) -> None:
    """Write the drafts, after every one of them is known to be fine."""
    known = project.by_id("contract")
    drafts: dict[str, Found] = {}
    for item in found:
        name = f"sys.{domain}.{snake(item.name)}"
        if not NAME.fullmatch(snake(item.name)):
            raise ConfigError(f"`{item.name}` gives no valid contract name.")
        if not item.columns:
            raise CheckFailedError(f"`{item.physical_name}` has no records to learn from.")
        if name in drafts:
            raise ConfigError(f"`{item.name}` and `{drafts[name].name}` would both be `{name}`.")
        if name in known:
            differences = compare(known[name].data, item)
            result.existing.append(Known(name, known[name].path, differences))
        else:
            drafts[name] = item
    for name, item in drafts.items():
        path = f"{FOLDER}/{name}.odcs.yaml"
        if (project.root / path).exists():
            raise ConfigError(f"{path} exists, but it is no contract `{name}`.")
        for column in item.columns:
            if parse_type(column.physical_type or "") is None:
                result.warnings.append(
                    f"{name}: `{column.name}` has the type {column.physical_type}, which the "
                    "harness does not load."
                )
    for name, item in drafts.items():
        path = f"{FOLDER}/{name}.odcs.yaml"
        header = (
            f"Draft from `harness discover {result.connection}`, {_size(item)}. Names of hosts are"
            " labels. Add descriptions and classification; the owner approves."
        )
        write_text(project.root / path, to_yaml(contract(name, domain, item, result), header))
        result.written.append(Draft(name, path, len(item.columns), item.rows))


def _size(item: Found) -> str:
    return f"{'a sample of ' if item.sampled else ''}{item.rows} rows"


def contract(name: str, domain: str, item: Found, result: Discovery) -> dict[str, Any]:
    """Return a draft contract."""
    keys = [column.name for column in item.columns if column.primary_key]
    properties = []
    for column in item.columns:
        kind = parse_type(column.physical_type or "")
        entry: dict[str, Any] = {
            "name": column.name,
            "logicalType": kind.kind if kind else "string",
            "physicalType": column.physical_type or "varchar",
        }
        if not column.nullable:
            entry["required"] = True
        if column.name in keys:
            entry |= {"primaryKey": True, "primaryKeyPosition": keys.index(column.name) + 1}
        properties.append(entry | {"classification": "unclassified"})
    return {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": name,
        "name": item.name,
        "version": "0.1.0",
        "status": "draft",
        "domain": domain,
        "servers": [{"server": result.connection, **item.server}],
        "schema": [
            {
                "name": item.name,
                "physicalName": item.physical_name,
                "physicalType": item.kind,
                "properties": properties,
            }
        ],
        "customProperties": [{"property": "harness.kind", "value": "sys"}],
    }


def compare(known: Mapping[str, Any], item: Found) -> list[str]:
    """Return what is different at the source. A sample only tells about kinds of values."""
    table: Mapping[str, Any] = next((value for _, value in find(known, "schema.*")), {})
    declared = {str(entry["name"]): entry for entry in table.get("properties") or ()}
    differences = []
    for column in item.columns:
        entry = declared.pop(column.name, None)
        shown = column.physical_type or "text"
        if entry is None:
            differences.append(f"new column {column.name} ({shown})")
            continue
        old, new = parse_type(str(entry.get("physicalType") or "")), parse_type(shown)
        if old and new and (old.kind != new.kind if item.sampled else difference(old, new)):
            differences.append(f"{column.name} was {entry['physicalType']} and is now {shown}")
        if column.nullable and entry.get("required"):
            differences.append(f"{column.name} is required but can be empty")
    return differences + [f"{name} is gone" for name in declared]
