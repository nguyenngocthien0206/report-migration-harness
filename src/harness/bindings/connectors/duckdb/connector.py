"""Reads and writes a DuckDB file, the reference engine."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from threading import Timer
from typing import Any

import duckdb

from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import ColumnInfo, QueryResult

SCHEME = "duckdb:///"
BATCH = 10_000
# Texts, quoted names and comments: a colon in there starts no parameter.
PLAIN_OR_QUOTED = re.compile(
    r"('(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|--[^\n]*|/\*.*?\*/)|(?<![:\w]):([A-Za-z_]\w*)", re.DOTALL
)
# A source must not reach files, other databases or the network.
LOCKED: dict[str, str | bool | int | float | list[str]] = {
    "enable_external_access": "false",
    "autoinstall_known_extensions": "false",
    "autoload_known_extensions": "false",
    "lock_configuration": "true",
}


def quote(name: str) -> str:
    """Return a name in quotes."""
    return '"' + name.replace('"', '""') + '"'


class DuckDbConnector:
    """One DuckDB file, or a database in memory. Read-only unless the caller asks to write."""

    name = "duckdb"
    layer = "connectors"
    version = "0.1.0"

    def __init__(
        self, *, name: str, url: str, dialect: str = "duckdb", read_only: bool = True
    ) -> None:
        """Open the file. `name` is the connection of `harness.yaml`, for messages."""
        self.dialect = dialect
        self.read_only = read_only
        self._label = name
        self._in_transaction = False
        if not url.startswith(SCHEME):
            raise ConfigError(f"Connection `{name}` is no DuckDB address (duckdb:///<file>).")
        path = self._path = url.removeprefix(SCHEME)
        if read_only and not Path(path).is_file():
            raise InfrastructureError(f"Connection `{name}`: its DuckDB file does not exist.")
        if not read_only:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self._connection = duckdb.connect(path, read_only=read_only, config=LOCKED)
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None

    def query(
        self,
        sql: str,
        params: Mapping[str, Any] | None = None,
        *,
        max_rows: int,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        """Run a SELECT and return at most `max_rows` rows, within a time limit."""
        # The timer starts before the query, so it needs the cursor that will run it.
        cursor = self._cursor()
        timer = Timer(timeout_seconds, cursor.interrupt) if timeout_seconds else None
        if timer is not None:
            timer.start()
        try:
            rows = self._select(sql, params, cursor).fetchmany(max_rows + 1)
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None
        finally:
            if timer is not None:
                timer.cancel()
        columns = tuple(str(item[0]) for item in cursor.description or ())
        return QueryResult(columns, tuple(map(tuple, rows[:max_rows])), len(rows) > max_rows)

    def stream(
        self, sql: str, params: Mapping[str, Any] | None = None, *, batch_size: int = BATCH
    ) -> Iterator[list[tuple[Any, ...]]]:
        """Run a SELECT and yield all its rows in batches."""
        cursor = self._select(sql, params)
        try:
            while rows := cursor.fetchmany(batch_size):
                yield rows
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None

    def _cursor(self) -> duckdb.DuckDBPyConnection:
        # A cursor of its own, so that two streams can be read at the same time. Inside a
        # transaction it would not see the changes, so there the connection itself is used.
        return self._connection if self._in_transaction else self._connection.cursor()

    def _select(
        self,
        sql: str,
        params: Mapping[str, Any] | None,
        cursor: duckdb.DuckDBPyConnection | None = None,
    ) -> duckdb.DuckDBPyConnection:
        text = PLAIN_OR_QUOTED.sub(lambda m: m[1] or f"${m[2]}", sql) if params else sql
        try:
            kinds = [statement.type for statement in duckdb.extract_statements(text)]
            if kinds != [duckdb.StatementType.SELECT]:
                raise ConfigError("Only one SELECT is allowed here.")
            cursor = cursor or self._cursor()
            return cursor.execute(text, dict(params)) if params else cursor.execute(text)
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None

    def execute(self, sql: str) -> None:
        """Run a statement. Refused when the connector is read-only."""
        self._check_writable()
        try:
            self._connection.execute(sql)
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Keep everything that the body does, or nothing when it raises."""
        self.execute("begin")
        self._in_transaction = True
        try:
            yield
        except BaseException:
            self._connection.rollback()
            raise
        else:
            self.execute("commit")
        finally:
            self._in_transaction = False

    def insert(self, relation: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        """Insert rows into a relation, whose name is already quoted. Return their number."""
        self._check_writable()
        count = 0
        try:
            found = self._connection.execute(f"describe {relation}").fetchall()
            types = {str(row[0]): str(row[1]) for row in found}
            # One list per column: `executemany` takes about 75 times as long.
            values = ", ".join(f"unnest(${i}::{types[c]}[])" for i, c in enumerate(columns, 1))
            names = ", ".join(map(quote, columns))
            for batch in batched(rows, BATCH):
                self._connection.execute(
                    f"insert into {relation} ({names}) select {values}",
                    [list(column) for column in zip(*batch, strict=True)],
                )
                count += len(batch)
        except duckdb.Error as error:
            raise InfrastructureError(self._message(error)) from None
        return count

    def list_relations(self, schema: str) -> Sequence[str]:
        """List tables and views of a schema, sorted by name."""
        sql = "select table_name from information_schema.tables where table_schema = :s order by 1"
        return [str(row[0]) for batch in self.stream(sql, {"s": schema}) for row in batch]

    def describe(self, schema: str, relation: str) -> Sequence[ColumnInfo]:
        """Describe the columns of one relation, in ordinal order. Empty when there is none."""
        where = {"s": schema, "t": relation}
        keys = {
            str(row[0])
            for row in self.query(
                "select unnest(constraint_column_names) from duckdb_constraints()"
                " where schema_name = :s and table_name = :t and constraint_type = 'PRIMARY KEY'",
                where,
                max_rows=1000,
            ).rows
        }
        columns = self.query(
            "select column_name, data_type, is_nullable from information_schema.columns"
            " where table_schema = :s and table_name = :t order by ordinal_position",
            where,
            max_rows=10_000,
        ).rows
        return [ColumnInfo(str(n), str(t).lower(), y == "YES", n in keys) for n, t, y in columns]

    @staticmethod
    def read_parquet(path: Path) -> tuple[Sequence[ColumnInfo], Iterator[dict[str, Any]]]:
        """Return the columns of a Parquet file and its records."""
        # This one has to reach a file, so it gets a database of its own.
        connection = duckdb.connect()
        try:
            cursor = connection.execute("select * from read_parquet($1)", [str(path)])
        except duckdb.Error as error:
            raise CheckFailedError(
                f"{path.name} is no Parquet file that DuckDB can read."
            ) from error
        names = [str(item[0]) for item in cursor.description or ()]
        columns = [
            ColumnInfo(name, str(item[1]).lower(), True)
            for name, item in zip(names, cursor.description or (), strict=True)
        ]

        def records() -> Iterator[dict[str, Any]]:
            while rows := cursor.fetchmany(BATCH):
                yield from (dict(zip(names, row, strict=True)) for row in rows)

        return columns, records()

    def close(self) -> None:
        """Release the file."""
        self._connection.close()

    def _check_writable(self) -> None:
        if self.read_only:
            raise ConfigError(f"Connection `{self._label}` is read-only.")

    def _message(self, error: duckdb.Error) -> str:
        text = str(error)
        if self._path:
            text = text.replace(self._path, "***")  # the address can be a secret
        return f"connection `{self._label}`: {' '.join(text.split())[:400]}"
