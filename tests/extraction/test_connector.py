"""The read-only `sqlalchemy` connector, on SQLite: no server and no driver needed."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy.exc import DBAPIError

from harness.bindings.connectors.sqlalchemy.connector import SqlAlchemyConnector
from harness.errors import ConfigError, InfrastructureError
from harness.interfaces import Connector

SECRET = "Pa55-not-a-real-one"  # noqa: S105  # pragma: allowlist secret


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as connection:
        connection.execute("create table sales (id integer not null, total numeric)")
        connection.executemany("insert into sales values (?, ?)", [(1, 10), (2, 20), (3, None)])
        connection.execute("create view big as select * from sales where total > 10")
    return path


@pytest.fixture
def connector(file: Path) -> SqlAlchemyConnector:
    return SqlAlchemyConnector(name="legacy", url=f"sqlite:///{file}", dialect="sqlite")


def test_it_is_a_connector(connector: SqlAlchemyConnector) -> None:
    checked: Connector = connector
    assert checked.read_only


def test_query_returns_rows_up_to_the_limit(connector: SqlAlchemyConnector) -> None:
    sql = "select id, total from sales order by id"
    everything = connector.query(sql, max_rows=3)
    assert (everything.columns, everything.truncated) == (("id", "total"), False)
    assert everything.rows == ((1, 10), (2, 20), (3, None))
    part = connector.query(sql, max_rows=2)
    assert (len(part.rows), part.truncated) == (2, True)


def test_query_takes_parameters_and_leaves_colons_alone(connector: SqlAlchemyConnector) -> None:
    with_parameter = connector.query(
        "select id from sales where id > :low order by id", {"low": 1}, max_rows=9
    )
    assert with_parameter.rows == ((2,), (3,))
    assert connector.query("select '10:30' as t, '%d' as f", max_rows=9).rows == (("10:30", "%d"),)


@pytest.mark.parametrize(
    "sql",
    ["delete from sales", "  update sales set total = 0", "drop table sales", "exec dbo.p", ""],
)
def test_only_select_runs(connector: SqlAlchemyConnector, sql: str) -> None:
    with pytest.raises(ConfigError, match="read-only"):
        connector.query(sql, max_rows=1)
    with pytest.raises(ConfigError, match="read-only"):
        connector.execute(sql)
    assert len(connector.query("select * from sales", max_rows=9).rows) == 3


@pytest.mark.parametrize(
    "sql",
    [
        "with old as (select 1 as id) delete from sales where id in (select id from old)",
        "select * into copy from sales",
        "select 1; drop table sales",
        "select 1 /* harmless */; DELETE FROM sales",
    ],
)
def test_a_write_behind_a_select_is_refused(connector: SqlAlchemyConnector, sql: str) -> None:
    with pytest.raises(ConfigError, match="read-only"):
        connector.query(sql, max_rows=9)


def test_words_in_texts_and_names_are_no_writes(connector: SqlAlchemyConnector) -> None:
    sql = "select 'it''s an update' as a, 1 as [delete], 2 as \"into\" -- drop it"
    assert connector.query(sql, max_rows=9).rows == (("it's an update", 1, 2),)


def test_relations_and_columns(connector: SqlAlchemyConnector) -> None:
    assert connector.list_relations("main") == ["big", "sales"]
    columns = [(c.name, c.physical_type, c.nullable) for c in connector.describe("main", "sales")]
    assert columns == [("id", "integer", False), ("total", "numeric", True)]
    connector.close()


def test_an_error_shows_neither_address_nor_statement(tmp_path: Path) -> None:
    missing = tmp_path / "no-such-folder" / "x.db"
    broken = SqlAlchemyConnector(name="legacy", url=f"sqlite:///{missing}", dialect="sqlite")
    with pytest.raises(InfrastructureError) as caught:
        broken.query("select 1 as hidden_word", max_rows=1)
    assert "legacy" in str(caught.value)
    assert "hidden_word" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_a_password_never_shows() -> None:
    url = f"mssql+pyodbc://reader:{SECRET}@db.internal.example:1433/SalesDB?driver=Missing"
    # Without unixODBC it fails at the first line, without Microsoft's driver at the second.
    with pytest.raises((ConfigError, InfrastructureError), match="ODBC") as caught:
        SqlAlchemyConnector(name="legacy", url=url, dialect="tsql").query("select 1", max_rows=1)
    assert SECRET not in repr(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "address",
    [
        f"reader:12?ab@{SECRET}@host/db",  # `?` starts the options, so the rest looks like one
        f"?odbc_connect=DRIVER%3DMissing%3BSERVER%3Dx%3BUID%3Dreader%3BPWD%3D{SECRET}",
    ],
)
def test_a_password_in_the_options_never_shows(address: str) -> None:
    url = f"mssql+pyodbc://{address}"
    with pytest.raises((ConfigError, InfrastructureError)) as caught:
        SqlAlchemyConnector(name="legacy", url=url, dialect="tsql").query("select 1", max_rows=1)
    assert SECRET not in repr(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("value", [SECRET, f"{{{SECRET};x}}"])
def test_a_password_in_the_answer_of_the_driver_is_hidden(value: str) -> None:
    connector = SqlAlchemyConnector(name="legacy", url="sqlite://", dialect="tsql")
    connector._url = connector._url.update_query_dict({"odbc_connect": f"UID=sa;PWD={value}"})
    error = DBAPIError("select 1", None, Exception(f"refused PWD={value}; {value.strip('{}')}"))
    assert SECRET not in connector._message(error)


def test_a_user_name_may_hold_an_at_sign() -> None:
    url = "mssql+pyodbc://host/db?UID=me%40corp.example"
    try:
        SqlAlchemyConnector(name="legacy", url=url, dialect="tsql")
    except ConfigError as error:  # without unixODBC
        assert "URL encoding" not in str(error)


@pytest.mark.parametrize("url", [f"reader:{SECRET}", f"nosuch://u:{SECRET}@host/db", ""])
def test_a_wrong_address_is_not_repeated(url: str) -> None:
    with pytest.raises(ConfigError) as caught:
        SqlAlchemyConnector(name="legacy", url=url, dialect="tsql")
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None


class FakeResult:
    def __init__(self, rows: list[tuple[object, ...]] | None) -> None:
        self.returns_rows = rows is not None
        self._rows = rows or []

    def fetchmany(self, size: int) -> list[tuple[object, ...]]:
        return self._rows[:size]

    def keys(self) -> list[str]:
        return ["Region", "Total"]


class FakeConnection:
    def __init__(self, engine: FakeEngine) -> None:
        self.engine = engine

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def execute(self, statement: object, params: dict[str, object]) -> FakeResult:
        if self.engine.error is not None:
            raise self.engine.error
        self.engine.sent.append((str(statement), params))
        return FakeResult(self.engine.rows)

    def rollback(self) -> None:
        self.engine.rolled_back += 1


class FakeEngine:
    """Stands in for SQL Server: it records the text and the bound values of a call."""

    def __init__(self, rows: list[tuple[object, ...]] | None) -> None:
        self.rows = rows
        self.sent: list[tuple[str, dict[str, object]]] = []
        self.rolled_back = 0
        self.error: Exception | None = None

    def connect(self) -> FakeConnection:
        return FakeConnection(self)


def server(rows: list[tuple[object, ...]] | None) -> tuple[SqlAlchemyConnector, FakeEngine]:
    connector = SqlAlchemyConnector(name="legacy", url="sqlite://", dialect="tsql")
    engine = FakeEngine(rows)
    connector._engine = engine  # type: ignore[assignment]
    return connector, engine


def test_call_binds_the_values_and_rolls_back() -> None:
    connector, engine = server([("North", 10), ("South", 20), ("West", 30)])
    value = "x'; drop table sales; --"
    result = connector.call("dbo.usp_Sales", {"FromDate": "2026-03-01", "Note": value}, max_rows=2)
    assert result.columns == ("Region", "Total")
    assert result.rows == (("North", 10), ("South", 20))
    assert result.truncated
    [(text, params)] = engine.sent
    assert text == "SET NOCOUNT ON; EXEC dbo.usp_Sales @FromDate = :FromDate, @Note = :Note"
    assert params == {"FromDate": "2026-03-01", "Note": value}
    assert value not in text
    assert engine.rolled_back == 1


def test_call_without_parameters_or_rows() -> None:
    connector, engine = server(None)
    result = connector.call("usp_Refresh", {}, max_rows=5)
    assert (result.columns, result.rows, result.truncated) == ((), (), False)
    assert engine.sent == [("SET NOCOUNT ON; EXEC usp_Refresh", {})]


def test_call_runs_on_sql_server_only(connector: SqlAlchemyConnector) -> None:
    with pytest.raises(ConfigError, match="SQL Server only"):
        connector.call("dbo.usp_Sales", {}, max_rows=5)


@pytest.mark.parametrize(
    ("procedure", "params"),
    [
        ("dbo.usp_Sales; drop table x", {}),
        ("a.b.c.d", {}),
        ("[dbo].[usp_Sales]", {}),
        ("dbo.usp_Sales", {"From = 1; --": 1}),
        ("dbo.usp_Sales", {"@FromDate": 1}),
    ],
)
def test_call_refuses_names_that_could_change_the_text(
    procedure: str, params: dict[str, object]
) -> None:
    connector, engine = server([])
    with pytest.raises(ConfigError, match="cannot be called"):
        connector.call(procedure, params, max_rows=5)
    assert engine.sent == []


def test_a_failed_call_shows_the_cause_but_not_the_statement() -> None:
    connector, engine = server([])
    cause = Exception("Could not find stored procedure 'dbo.usp_Sales'.")
    engine.error = DBAPIError("SET NOCOUNT ON; EXEC dbo.usp_Sales @A = :A", {"A": 1}, cause)
    with pytest.raises(InfrastructureError) as raised:
        connector.call("dbo.usp_Sales", {"A": 1}, max_rows=5)
    assert "Could not find stored procedure" in str(raised.value)
    assert "NOCOUNT" not in str(raised.value)
