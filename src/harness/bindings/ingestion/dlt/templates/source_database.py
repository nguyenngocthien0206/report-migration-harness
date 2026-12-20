"""Reads a table: SQL databases through `dlt.sources.sql_database`, a DuckDB file directly."""

from __future__ import annotations

import datetime as dt
import os
from collections.abc import Iterator
from typing import Any

import dlt

CHUNK = 10_000


def read(job: dict[str, Any], highest: Any) -> Any:
    """Return the resource that yields the rows of the source table.

    An incremental run reads from the highest cursor value of landing on, that value included: rows
    can have come at the very same moment. `LandingRows` drops the ones that did not change.
    """
    source = job["source"]
    address = os.environ.get(source["address_ref"]) or source["default_address"]
    names = [column["source"] for column in job["columns"] if not column["lost"]]
    cursor, start, rounded = None, None, False
    if job["mode"] == "incremental":
        column = next(column for column in job["columns"] if column["name"] == job["cursor"])
        cursor = column["source"]
        rounded = source["dialect"] == "tsql" and column["declared"] == "datetime"
        start = start_value(column, job["initial"] if highest is None else highest)
    if address.startswith("duckdb:///"):
        return duckdb_table(address.removeprefix("duckdb:///"), source, names, cursor, start)

    import sqlalchemy as sa
    from dlt.sources.sql_database import sql_table

    def only_new(query: Any, table: Any) -> Any:
        if cursor is None:
            return query
        field = table.c[cursor]
        if start is None:
            return query.where(field.is_not(None))
        # SQL Server rounds a `datetime`. Against an unrounded value a row would not equal itself.
        first = sa.cast(sa.literal(start), sa.DATETIME()) if rounded else start
        return query.where(field >= first)

    return sql_table(
        sa.create_engine(address),
        source["table"],
        schema=source["object_schema"],
        included_columns=names,
        query_adapter_callback=only_new,
        chunk_size=CHUNK,
        reflection_level="minimal",  # the job has the types
    )


def start_value(column: dict[str, Any], value: Any) -> Any:
    """Return the first cursor value to read. Landing keeps UTC, so a zoned source is told so."""
    if column["kind"] == "timestamp" and isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    if isinstance(value, dt.datetime) and value.tzinfo is None and column["zoned"]:
        return value.replace(tzinfo=dt.UTC)
    return value


def duckdb_table(
    path: str, source: dict[str, Any], names: list[str], cursor: str | None, start: Any
) -> Any:
    """Return the resource for a table in a DuckDB file.

    Its SQLAlchemy dialect is not used: it turns decimals into floats (docs/REFERENCES.md).
    """
    import duckdb

    def quoted(name: str) -> str:
        return '"' + name.replace('"', '""') + '"'

    sql = (
        f"select {', '.join(map(quoted, names))}"  # noqa: S608 - the names are quoted
        f" from {quoted(source['object_schema'])}.{quoted(source['table'])}"
    )

    values = []
    if cursor is not None:
        sql += f" where {quoted(cursor)} is not null"
    if cursor is not None and start is not None:
        sql, values = f"{sql} and {quoted(cursor)} >= $1", [start]

    @dlt.resource(name="source_table")
    def source_table() -> Iterator[Any]:
        with duckdb.connect(path, read_only=True) as connection:
            found = connection.execute(sql, values)
            while rows := found.fetchmany(CHUNK):
                yield [dict(zip(names, row, strict=True)) for row in rows]

    return source_table()
