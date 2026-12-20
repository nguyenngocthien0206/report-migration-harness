"""Reads a table: SQL databases through `dlt.sources.sql_database`, a DuckDB file directly."""

from __future__ import annotations

import datetime as dt
import os
from collections.abc import Iterator
from typing import Any

import dlt

CHUNK = 10_000


def read(job: dict[str, Any]) -> Any:
    """Return the resource that yields the rows of the source table."""
    source = job["source"]
    address = os.environ.get(source["address_ref"]) or source["default_address"]
    names = [column["source"] for column in job["columns"] if not column["lost"]]
    start = start_value(job) if job["mode"] == "incremental" else None
    if address.startswith("duckdb:///"):
        return duckdb_table(address.removeprefix("duckdb:///"), source, names, start)

    import sqlalchemy as sa
    from dlt.sources.sql_database import sql_table

    return sql_table(
        sa.create_engine(address),
        source["table"],
        schema=source["object_schema"],
        included_columns=names,
        incremental=start,
        chunk_size=CHUNK,
        reflection_level="minimal",  # the job has the types
    )


def start_value(job: dict[str, Any]) -> Any:
    """Return the cursor: dlt remembers its last value in the target.

    Rows with that same value are read again. By default dlt drops those with a known key, and loses
    a row that changed at that very moment. `LandingRows` compares the whole row instead.
    """
    cursor = next(column for column in job["columns"] if column["name"] == job["cursor"])
    initial = job["initial"]
    if cursor["kind"] == "timestamp" and isinstance(initial, str):
        initial = dt.datetime.fromisoformat(initial)
    return dlt.sources.incremental(
        cursor["source"],
        initial_value=initial,
        primary_key=(),  # no comparison by dlt
        on_cursor_value_missing="exclude",
    )


def duckdb_table(path: str, source: dict[str, Any], names: list[str], first: Any) -> Any:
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

    # dlt only connects a cursor to its state when it is the default of an argument.
    @dlt.resource(name="source_table")
    def source_table(start: Any = first) -> Iterator[Any]:
        condition, values = "", []
        if start is not None:
            condition = f" where {quoted(start.cursor_path)} is not null"
            if start.last_value is not None:
                condition, values = f" where {quoted(start.cursor_path)} >= $1", [start.last_value]
        with duckdb.connect(path, read_only=True) as connection:
            cursor = connection.execute(sql + condition, values)
            while rows := cursor.fetchmany(CHUNK):
                yield [dict(zip(names, row, strict=True)) for row in rows]

    return source_table()
