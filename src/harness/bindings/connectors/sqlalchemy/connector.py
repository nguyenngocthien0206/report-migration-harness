"""Reads a database through SQLAlchemy. It never writes: legacy sources are read-only (SPEC 20).

Errors are raised `from None`: the text of the cause can hold the address with the password.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import (
    ArgumentError,
    DBAPIError,
    NoSuchModuleError,
    NoSuchTableError,
    SQLAlchemyError,
)

from harness.errors import ConfigError, InfrastructureError
from harness.interfaces import ColumnInfo, QueryResult

READS = re.compile(r"\s*(select|with)\b", re.IGNORECASE)
# The rollback is the real protection, but not every driver opens a transaction for every text.
WRITES = re.compile(
    r"\b(alter|create|delete|drop|exec|execute|grant|insert|into|merge|truncate|update)\b",
    re.IGNORECASE,
)
# Texts, quoted names and comments: a word in there does nothing.
QUOTED = re.compile(r"'(?:[^']|'')*'|\"[^\"]*\"|\[(?:[^\]]|\]\])*\]|--[^\n]*|/\*.*?\*/", re.DOTALL)

# A procedure name of up to three parts, and a parameter name: nothing else reaches the text.
PROCEDURE = re.compile(r"[A-Za-z_][\w$#]*(?:\.[A-Za-z_][\w$#]*){0,2}\Z")
PARAMETER = re.compile(r"[A-Za-z_]\w*\Z")

# Options of an address that may hold an `@` of their own.
WITH_AT = ("odbc_connect", "uid")
# A value in braces may hold a semicolon.
ODBC_SECRET = re.compile(
    r"\b(?:pwd|password|uid|server)\s*=\s*(\{(?:[^}]|\}\})*\}|[^;]+)", re.IGNORECASE
)


class SqlAlchemyConnector:
    """A read-only connection. Every query runs in a transaction that is rolled back."""

    name = "sqlalchemy"
    layer = "connectors"
    version = "0.1.0"
    read_only = True

    def __init__(self, *, name: str, url: str, dialect: str) -> None:
        """Prepare the engine. `name` is the connection of `harness.yaml`, for messages."""
        self.dialect = dialect
        self._label = name
        try:
            self._url = sa.make_url(url)
            query = {k: v for k, v in self._url.query.items() if k.lower() not in WITH_AT}
            if self._url.host and "@" in f"{self._url.host}{self._url.database}{query}":
                raise ValueError  # a part of the password was taken for what follows it
            self._engine = sa.create_engine(self._url, pool_pre_ping=True)
        except (ArgumentError, NoSuchModuleError, TypeError, ValueError):
            raise ConfigError(self._bad_address()) from None
        except ModuleNotFoundError as error:
            raise ConfigError(
                f"Connection `{name}` needs the Python package `{error.name}`."
            ) from None
        except ImportError as error:
            # `pyodbc` is there, but the driver manager of the system is not.
            raise ConfigError(
                f"Connection `{name}`: the database driver cannot start ({error}). For SQL Server "
                "install unixODBC and the Microsoft ODBC driver."
            ) from None

    def _bad_address(self) -> str:
        return (
            f"The address of connection `{self._label}` is no SQLAlchemy URL. Characters such as "
            "@ : / # % in a password must be written in URL encoding, for example %40 for @."
        )

    def query(
        self,
        sql: str,
        params: Mapping[str, Any] | None = None,
        *,
        max_rows: int,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        """Run a SELECT and return at most `max_rows` rows, within a time limit."""
        self._check(sql)
        try:
            with self._engine.connect() as connection:
                _limit(connection, timeout_seconds)
                result = self._run(connection, sql, params)
                rows = result.fetchmany(max_rows + 1)
                columns = tuple(result.keys())
                connection.rollback()
        except SQLAlchemyError as error:
            raise InfrastructureError(self._message(error)) from None
        return QueryResult(columns, tuple(map(tuple, rows[:max_rows])), len(rows) > max_rows)

    def call(self, procedure: str, params: Mapping[str, Any], *, max_rows: int) -> QueryResult:
        """Run a stored procedure and return its first result set (SPEC 6.6, `live` oracle).

        The values are bound, never written into the text, and the transaction is rolled back,
        so nothing the procedure writes is kept. Only SQL Server (`tsql`) is supported.
        """
        if self.dialect != "tsql":
            raise ConfigError(f"Connection `{self._label}`: procedures are run on SQL Server only.")
        if not PROCEDURE.match(procedure) or not all(map(PARAMETER.match, params)):
            raise ConfigError(f"`{procedure}` or one of its parameter names cannot be called.")
        given = ", ".join(f"@{name} = :{name}" for name in params)
        sql = f"SET NOCOUNT ON; EXEC {procedure} {given}".rstrip()
        try:
            with self._engine.connect() as connection:
                result = connection.execute(sa.text(sql), dict(params))
                rows = result.fetchmany(max_rows + 1) if result.returns_rows else []
                columns = tuple(result.keys()) if result.returns_rows else ()
                connection.rollback()
        except SQLAlchemyError as error:
            raise InfrastructureError(self._message(error)) from None
        return QueryResult(columns, tuple(map(tuple, rows[:max_rows])), len(rows) > max_rows)

    def stream(
        self, sql: str, params: Mapping[str, Any] | None = None, *, batch_size: int = 10_000
    ) -> Iterator[list[tuple[Any, ...]]]:
        """Run a SELECT and yield all its rows in batches."""
        self._check(sql)
        try:
            with self._engine.connect() as connection:
                result = self._run(connection.execution_options(stream_results=True), sql, params)
                while rows := result.fetchmany(batch_size):
                    yield [tuple(row) for row in rows]
                connection.rollback()
        except SQLAlchemyError as error:
            raise InfrastructureError(self._message(error)) from None

    @staticmethod
    def _check(sql: str) -> None:
        plain = QUOTED.sub(" ", sql)
        if not READS.match(sql) or WRITES.search(plain) or ";" in plain.rstrip().removesuffix(";"):
            raise ConfigError("This connection is read-only: only one SELECT is allowed.")

    @staticmethod
    def _run(
        connection: sa.Connection, sql: str, params: Mapping[str, Any] | None
    ) -> sa.CursorResult[Any]:
        # Without parameters the text goes to the driver as it is, so a colon has no meaning.
        if params:
            return connection.execute(sa.text(sql), dict(params))
        return connection.exec_driver_sql(sql)

    def execute(self, sql: str) -> None:
        """Refuse: this connection is read-only."""
        raise ConfigError(f"Connection `{self._label}` is read-only.")

    def list_relations(self, schema: str) -> Sequence[str]:
        """List tables and views of a schema, sorted by name."""
        inspector = self._inspector()
        return sorted({*inspector.get_table_names(schema), *inspector.get_view_names(schema)})

    def describe(self, schema: str, relation: str) -> Sequence[ColumnInfo]:
        """Describe the columns of one relation, in ordinal order. Empty when there is none."""
        try:
            inspector = self._inspector()
            columns = inspector.get_columns(relation, schema)
            keys = inspector.get_pk_constraint(relation, schema).get("constrained_columns") or ()
        except NoSuchTableError:
            return []
        except SQLAlchemyError as error:
            raise InfrastructureError(self._message(error)) from None
        return [
            ColumnInfo(
                item["name"],
                _type_name(str(item["type"])),
                bool(item["nullable"]),
                item["name"] in keys,
            )
            for item in columns
        ]

    def close(self) -> None:
        """Release the connection."""
        with suppress(SQLAlchemyError):
            self._engine.dispose()

    def _inspector(self) -> sa.Inspector:
        try:
            return sa.inspect(self._engine)
        except SQLAlchemyError as error:
            raise InfrastructureError(self._message(error)) from None

    def _message(self, error: SQLAlchemyError) -> str:
        """Return what the database said, without the statement and without the address."""
        original = error.orig if isinstance(error, DBAPIError) else None
        text = " ".join(str(original or type(error).__name__).split())
        inside = [
            text
            for value in ODBC_SECRET.findall(str(self._url.query.get("odbc_connect", "")))
            for text in (value, value.removeprefix("{").removesuffix("}"))
        ]
        for secret in (*inside, self._url.password, self._url.username, self._url.host):
            if secret:
                text = text.replace(str(secret), "***")
        hint = ""
        if "Can't open lib" in text or "no default driver" in text:
            hint = " Install the Microsoft ODBC driver for SQL Server first."
        return f"connection `{self._label}`: {text[:400]}{hint}"


def _limit(connection: sa.Connection, seconds: float | None) -> None:
    """Set the time limit of a query. `timeout` is an attribute of pyodbc connections (PEP 249
    has none); other drivers run without a limit of their own.
    """
    raw = connection.connection.driver_connection
    if raw is not None and hasattr(raw, "timeout"):
        raw.timeout = int(seconds or 0)


def _type_name(text: str) -> str:
    """Return a type as contracts write it: no collation, and no space between the numbers."""
    return re.sub(r"\s+collate\s.*$", "", text.lower()).replace(", ", ",")
