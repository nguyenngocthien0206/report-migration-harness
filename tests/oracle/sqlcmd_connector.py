# ruff: noqa: S608 (batches are built from the oracle SQL and checked names)
"""A legacy connector for tests: the oracle runs on SQL Server with `sqlcmd` in the container.

So `live` mode is tested on a real server without Microsoft's ODBC driver on this computer.

- `query(sql)` runs a SELECT and reads its rows as JSON (`FOR JSON PATH, INCLUDE_NULL_VALUES`),
  so NULL and an empty string stay apart and line breaks survive.
- `call(procedure, params)` cannot use `FOR JSON` on `EXEC`, so it inserts the result into a temp
  table (`INSERT ... EXEC`) whose columns are those of the result set, and reads that as JSON.
  The column types come from the golden bundle of the report (`tests/golden/bundles/<ID>`), the
  answer of extraction, as a driver would know them from the server.

Values come back as a driver gives them: `Decimal` for decimal and money, `int`, `date`,
`datetime`, `str` and None.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from estate.load_sqlserver import SqlServer
from harness.errors import InfrastructureError
from harness.interfaces import QueryResult

_DECIMAL = re.compile(r"^(?:decimal|numeric)\(\d+,\s*\d+\)$|^money$")
_INTEGERS = ("int", "bigint", "smallint", "tinyint")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")


def literal(value: Any) -> str:
    """A T-SQL literal of a parameter value."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, int | Decimal):
        return str(value)
    if isinstance(value, dt.datetime):
        return f"'{value.isoformat(sep=' ')}'"
    if isinstance(value, dt.date):
        return f"'{value.isoformat()}'"
    return "N'" + str(value).replace("'", "''") + "'"


def _convert(value: Any, sql_type: str | None) -> Any:
    if value is None:
        return None
    kind = (sql_type or "").lower()
    if _DECIMAL.match(kind):
        return Decimal(str(value))
    if kind in _INTEGERS:
        return int(value)
    if kind == "date":
        return dt.date.fromisoformat(str(value))
    if kind.startswith(("datetime", "smalldatetime")):
        return dt.datetime.fromisoformat(str(value))
    if kind == "bit":
        return bool(value)
    return value


class SqlcmdOracleConnector:
    """Reads one database of the server in the container as the administrator."""

    name, layer, version = "sqlcmd-oracle", "connectors", "0"
    dialect, read_only = "tsql", True

    def __init__(self, server: SqlServer, database: str, types: Mapping[str, str]) -> None:
        self.server, self.database, self.types = server, database, dict(types)
        self.statements: list[str] = []

    def _json(self, batch: str) -> list[dict[str, Any]]:
        self.statements.append(batch)
        output = self.server._sqlcmd("-d", self.database, "-y", "0", "-Q", batch)
        text = "".join(output.splitlines()).strip()
        if text in ("", "NULL"):
            return []
        rows = json.loads(text, parse_float=Decimal)
        if not isinstance(rows, list):
            raise InfrastructureError(text[:600])
        return rows

    def _result(
        self, rows: list[dict[str, Any]], columns: tuple[str, ...], max_rows: int
    ) -> QueryResult:
        found = tuple(
            tuple(_convert(row.get(name), self.types.get(name)) for name in columns)
            for row in rows[:max_rows]
        )
        return QueryResult(columns, found, len(rows) > max_rows)

    def query(
        self, sql: str, params: Mapping[str, Any] | None = None, *, max_rows: int
    ) -> QueryResult:
        """Run one SELECT whose columns all have a name."""
        assert not params, "the oracle binds no parameters into a SELECT"
        body = sql.strip().rstrip(";")
        batch = (
            "set nocount on; declare @rows nvarchar(max) = (select * from ("
            f"{body}\n) as oracle_rows for json path, include_null_values); select @rows"
        )
        rows = self._json(batch)
        columns = tuple(rows[0]) if rows else tuple(self.types)
        return self._result(rows, columns, max_rows)

    def call(self, procedure: str, params: Mapping[str, Any], *, max_rows: int) -> QueryResult:
        """Run `EXEC <procedure> @Name = <literal>, ...` and return its first result set."""
        assert _NAME.match(procedure), procedure
        given = ", ".join(
            f"@{name.lstrip('@')} = {literal(value)}" for name, value in params.items()
        )
        columns = tuple(self.types)
        table = ", ".join(f"[{name}] {sql_type} NULL" for name, sql_type in self.types.items())
        batch = (
            f"set nocount on; create table #oracle_rows ({table}); "
            f"insert into #oracle_rows exec {procedure} {given}; "
            "declare @rows nvarchar(max) = (select * from #oracle_rows"
            " for json path, include_null_values); select @rows"
        )
        return self._result(self._json(batch), columns, max_rows)

    def close(self) -> None:
        """Nothing stays open."""
