"""A connector for tests: it runs the queries with the `sqlcmd` of the container.

So the live scan is tested on a real server without Microsoft's ODBC driver on this computer. The
rows travel as JSON, because a definition has line breaks. `EXECUTE AS LOGIN` plays a login.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from estate.load_sqlserver import SqlServer
from harness.errors import InfrastructureError
from harness.interfaces import QueryResult


class SqlcmdConnector:
    """Reads as `login`, or as the administrator."""

    name, layer, version = "sqlcmd", "connectors", "0"
    dialect, read_only = "tsql", True

    def __init__(self, server: SqlServer, login: str | None = None) -> None:
        self.server, self.login = server, login
        self.queries: dict[str, QueryResult] = {}

    def query(
        self, sql: str, params: Mapping[str, Any] | None = None, *, max_rows: int
    ) -> QueryResult:
        """Run a SELECT whose columns all have a name. The same question is asked only once."""
        assert params is None
        if sql not in self.queries:
            self.queries[sql] = self._ask(sql, max_rows)
        return self.queries[sql]

    def _ask(self, sql: str, max_rows: int) -> QueryResult:
        who = f"execute as login = '{self.login}'; " if self.login else ""
        batch = f"set nocount on; {who}declare @rows nvarchar(max) = ({sql}\nfor json path, "
        batch += "include_null_values); select @rows"
        output = self.server._sqlcmd("-d", "master", "-y", "0", "-Q", batch)
        text = output.strip()
        rows = [] if text in ("", "NULL") else json.loads(text)
        if not isinstance(rows, list):
            raise InfrastructureError(text)
        found = tuple(tuple(row.values()) for row in rows[:max_rows])
        return QueryResult(tuple(rows[0]) if rows else (), found, len(rows) > max_rows)

    def close(self) -> None:
        """Nothing stays open."""
