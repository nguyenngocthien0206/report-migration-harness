"""Reads a source as a job describes it: its columns today, and its records as landing keeps them.

The built-in bindings load through these functions. Reconciliation reads the source again with them,
whatever binding loaded it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from harness.core.connect import database_address, open_database
from harness.core.ingestion.http import ApiReader
from harness.core.ingestion.models import Job
from harness.core.ingestion.readers import (
    FileProblem,
    file_checksum,
    matching_files,
    read_records,
)
from harness.core.ingestion.values import ValueProblem, convert, convert_record
from harness.core.registry import load
from harness.errors import CheckFailedError, InfrastructureError
from harness.interfaces import ColumnInfo, Connector, ParquetReader

type Row = dict[str, Any]
type Record = Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class SourceFile:
    """A file of a drop folder."""

    name: str
    path: Path
    content: bytes
    checksum: str

    def identity(self, key: Iterable[str]) -> tuple[str, ...]:
        """Return what makes this file the same as one that was loaded (`file_key`)."""
        return tuple(self.name if part == "name" else self.checksum for part in key)


def quoted(name: str, dialect: str) -> str:
    """Return a name of the source in quotes. MySQL has its own."""
    mark = "`" if dialect == "mysql" else '"'
    return f"{mark}{name.replace(mark, mark * 2)}{mark}"


def open_source(job: Job, root: Path, secrets: Mapping[str, str]) -> Connector:
    """Open the source database of a job, read-only."""
    source = job.database
    url = database_address(root, source.address_ref, source.default_address, secrets)
    connector: Connector = open_database(job.connection, url, source.dialect)
    return connector


def describe_table(job: Job, connector: Connector) -> list[ColumnInfo]:
    """Return the columns that the source table has now."""
    source = job.database
    columns = list(connector.describe(source.object_schema, source.table))
    if not columns:
        name = f"{source.object_schema}.{source.table}"
        raise InfrastructureError(f"Connection `{job.connection}` has no table {name}.")
    return columns


def select_statement(job: Job, *conditions: str) -> str:
    """Return the query for the loaded columns, in the order of the job."""
    source = job.database
    names = [quoted(c.source, source.dialect) for c in job.columns if not c.lost]
    table = f"{quoted(source.object_schema, source.dialect)}.{quoted(source.table, source.dialect)}"
    cursor = job.column(job.cursor).source if job.cursor else None
    where = [text.format(cursor=quoted(cursor, source.dialect)) for text in conditions if cursor]
    clause = f"\nwhere {' and '.join(where)}" if where else ""
    return f"select {', '.join(names)}\nfrom {table}{clause}\n"


def cursor_place(job: Job, name: str) -> str:
    """Return the placeholder for a cursor value in a query on the source.

    SQL Server keeps 1/300 of a second in a `datetime` and shows .007 for .00666. Against an
    unrounded parameter the row would not even equal itself.
    """
    column = job.column(job.cursor) if job.cursor else None
    rounded = column and job.database.dialect == "tsql" and column.declared == "datetime"
    return f"cast(:{name} as datetime)" if rounded else f":{name}"


def cursor_parameter(job: Job, value: Any) -> Any:
    """Return a cursor value of landing as the source compares it: with a zone where it has one."""
    if not job.cursor:
        return value
    column = job.column(job.cursor)
    if column.kind == "timestamp" and isinstance(value, str):
        value = datetime.fromisoformat(value)
    if isinstance(value, datetime) and value.tzinfo is None and column.zoned:
        return value.replace(tzinfo=UTC)
    return value


def highest_cursor(job: Job, root: Path, secrets: Mapping[str, str]) -> Any:
    """Return the highest cursor value of the source table as landing keeps it, or None."""
    source = job.database
    if not job.cursor:
        return None
    column = job.column(job.cursor)
    table = f"{quoted(source.object_schema, source.dialect)}.{quoted(source.table, source.dialect)}"
    sql = f"select max({quoted(column.source, source.dialect)}) from {table}"  # noqa: S608
    connector = open_source(job, root, secrets)
    try:
        ((value,),) = [row for batch in connector.stream(sql, None) for row in batch]
    finally:
        connector.close()
    return convert(value, {**column.model_dump(), "nullable": True})


def table_rows(
    job: Job, connector: Connector, sql: str, params: Mapping[str, Any] | None
) -> Iterator[Row]:
    """Yield the rows of a query on the source table as landing keeps them."""
    names = [column.source for column in job.columns if not column.lost]
    records = (
        dict(zip(names, values, strict=True))
        for batch in connector.stream(sql, params)
        for values in batch
    )
    yield from converted(job, records, lambda number: f"row {number}")


def converted(
    job: Job,
    records: Iterable[Record],
    place: Callable[[int], str],
    known: Iterable[str] = (),
) -> Iterator[Row]:
    """Yield records as landing rows. `place` says where a record stands, for messages."""
    columns = [column.model_dump() for column in job.columns]
    known = list(known)
    for number, record in enumerate(records, 1):
        try:
            yield convert_record(record, columns, known)
        except ValueProblem as error:
            raise CheckFailedError(f"{job.spec}: {place(number)}: {error}.") from None


def list_files(job: Job, root: Path, secrets: Mapping[str, str]) -> list[SourceFile]:
    """Return the files of the drop folder, sorted by name."""
    source = job.files
    location = secrets.get(source.location_ref or "") or source.location or ""
    folder = root / location
    if not folder.is_dir():
        raise InfrastructureError(f"Connection `{job.connection}`: the folder does not exist.")
    found = []
    for path in matching_files(folder, source.pattern):
        content = path.read_bytes()
        name = path.relative_to(folder).as_posix()
        found.append(SourceFile(name, path, content, file_checksum(content)))
    return found


def read_file(job: Job, file: SourceFile) -> tuple[list[ColumnInfo], Iterator[Row]]:
    """Return the fields of a file and its rows as landing keeps them.

    Only Parquet knows types. The other formats give an empty one.
    """
    source = job.files
    if source.format == "parquet":
        reader: ParquetReader = load("connectors", "duckdb")
        columns, records = reader.read_parquet(file.path)
        fields = list(columns)
        return fields, converted(job, records, lambda n: f"{file.name}, record {n}")
    names = [column.source for column in job.columns]
    lines: list[int] = [0]
    try:
        header, numbered = read_records(
            file.content,
            source.format,
            delimiter=source.delimiter,
            encoding=source.encoding,
            header=None if source.header else names,
        )
    except FileProblem as error:
        raise CheckFailedError(f"{job.spec}: {file.name} cannot be loaded: {error}.") from None

    def records_of() -> Iterator[Record]:
        try:
            for number, record in numbered:
                lines[0] = number
                yield record
        except FileProblem as error:
            raise CheckFailedError(f"{job.spec}: {file.name}: {error}.") from None

    what = "line" if source.format in ("csv", "jsonl") else "record"
    rows = converted(job, records_of(), lambda _: f"{file.name}, {what} {lines[0]}")
    return [ColumnInfo(name, "", True) for name in header], rows


def open_api(job: Job, secrets: Mapping[str, str]) -> ApiReader:
    """Return a reader for the API of a job."""
    source = job.api
    base_url = secrets.get(source.base_url_ref or "") or source.base_url or ""
    token = secrets[source.auth_ref] if source.auth_ref else None
    return ApiReader(source, base_url, token)


def since_text(job: Job, value: Any) -> str | None:
    """Return a cursor value as text for the API. Landing keeps UTC, so the text says so."""
    if value is None or not job.cursor:
        return None
    if isinstance(value, datetime) and value.tzinfo is None and job.column(job.cursor).zoned:
        value = value.replace(tzinfo=UTC)
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def new_files(
    job: Job, files: Iterable[SourceFile], landed: Iterable[tuple[str, str]]
) -> list[SourceFile]:
    """Return the files to load: all for a full load, else those that landing does not have."""
    if job.mode == "full":
        return list(files)
    key = job.files.key
    parts = {"name": 0, "checksum": 1}
    # With the name alone as key, a changed file loads again; one that did not change never does.
    compared = key if "checksum" in key else [*key, "checksum"]
    known = {tuple(item[parts[part]] for part in compared) for item in landed}
    found = []
    for file in files:
        identity = file.identity(compared)
        if identity not in known:
            known.add(identity)
            found.append(file)
    return found


def api_rows(
    job: Job, secrets: Mapping[str, str], since: str | None, *, strict: bool = True
) -> Iterator[Row]:
    """Yield the records of an API as landing keeps them.

    `strict` stops at a field that was not there when the harness looked at the structure. It would
    be lost in silence.
    """
    known = [*(column.source for column in job.columns), *job.ignored] if strict else []
    for number, page in enumerate(open_api(job, secrets).pages(since), 1):
        yield from converted(job, page, partial("page {}, record {}".format, number), known)
