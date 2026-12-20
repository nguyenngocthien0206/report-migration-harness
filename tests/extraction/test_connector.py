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
