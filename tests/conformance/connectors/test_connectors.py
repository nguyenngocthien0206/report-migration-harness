"""Conformance of connectors (SPEC 12): type round trips, read-only enforcement, row limits.

Every full connector runs the same tests against a file database, so no server is needed. What only
`sqlalchemy` has, such as hiding a password, is in `tests/extraction/test_connector.py`.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from harness.core.registry import discover_bindings, load
from harness.errors import ConfigError, InfrastructureError
from harness.interfaces import Connector

TABLE = [
    "create table sales (region varchar(3) not null, id integer not null, note varchar, paid bool,"
    " primary key (region, id))",
    "insert into sales values ('HN ', 1, 'Tết sum vầy', true), ('HCM', 2, '', false),"
    " ('DN', 9007199254740993, null, null)",
    "create view big as select * from sales where id > 1",
]
ROWS = (("HN ", 1, "Tết sum vầy"), ("HCM", 2, ""), ("DN", 9007199254740993, None))


def duckdb_file(folder: Path) -> str:
    path = folder / "source.duckdb"
    with duckdb.connect(str(path)) as connection:
        for statement in TABLE:
            connection.execute(statement.replace("id integer", "id bigint"))
    return f"duckdb:///{path}"


def sqlite_file(folder: Path) -> str:
    path = folder / "source.sqlite"
    with sqlite3.connect(path) as connection:
        for statement in TABLE:
            connection.execute(statement)
    connection.close()
    return f"sqlite:///{path}"


# How to make a database for each connector: its URL, dialect and the schema of the tables.
SOURCES: dict[str, tuple[Callable[[Path], str], str, str]] = {
    "duckdb": (duckdb_file, "duckdb", "main"),
    "sqlalchemy": (sqlite_file, "sqlite", "main"),
}
FULL = [i.name for i in discover_bindings("connectors") if i.target_status == "full"]
SELECT = "select region, id, note from sales order by id"


def test_every_full_connector_is_covered() -> None:
    """A new connector needs a database here, and then runs every test below."""
    assert sorted(SOURCES) == sorted(FULL)
    assert len(FULL) >= 2


@pytest.fixture(params=sorted(SOURCES))
def opened(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[tuple[Connector, str]]:
    make, dialect, schema = SOURCES[request.param]
    connector = load("connectors", request.param)(
        name="legacy", url=make(tmp_path), dialect=dialect
    )
    yield connector, schema
    connector.close()


@pytest.fixture
def connector(opened: tuple[Connector, str]) -> Connector:
    return opened[0]


def count(connector: Connector) -> int:
    number: int = connector.query("select count(*) from sales", max_rows=1).rows[0][0]
    return number


# --- type round trips -----------------------------------------------------------------------------


def test_values_come_back_as_they_are(connector: Connector) -> None:
    """Spaces at the end, an empty text next to null, and a number that a float cannot hold."""
    result = connector.query(SELECT, max_rows=10)
    assert result.columns == ("region", "id", "note")
    assert result.rows == ROWS
    assert result.truncated is False


def test_the_source_is_read_only_by_default(connector: Connector) -> None:
    assert connector.read_only is True


# --- row limits -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("limit", "rows", "truncated"), [(1, 1, True), (3, 3, False), (9, 3, False)]
)
def test_query_stops_at_the_limit(
    connector: Connector, limit: int, rows: int, truncated: bool
) -> None:
    result = connector.query(SELECT, max_rows=limit)
    assert (len(result.rows), result.truncated) == (rows, truncated)


def test_stream_gives_every_row_in_batches(connector: Connector) -> None:
    batches = list(connector.stream(SELECT, batch_size=2))
    assert [len(batch) for batch in batches] == [2, 1]
    assert tuple(row for batch in batches for row in batch) == ROWS
    assert list(connector.stream("select id from sales where id < 0", batch_size=2)) == []


def test_two_streams_can_be_read_side_by_side(connector: Connector) -> None:
    left = connector.stream("select id from sales order by id", batch_size=1)
    right = connector.stream("select id from sales order by id desc", batch_size=1)
    pairs = [(a[0][0], b[0][0]) for a, b in zip(left, right, strict=True)]
    assert pairs == [(1, 9007199254740993), (2, 2), (9007199254740993, 1)]


def test_a_stream_that_is_left_early_blocks_nothing(connector: Connector) -> None:
    stream = connector.stream(SELECT, batch_size=1)
    assert len(next(stream)) == 1
    del stream
    assert count(connector) == 3


# --- parameters -----------------------------------------------------------------------------------


def test_named_parameters_are_values_and_never_sql(connector: Connector) -> None:
    trick = "x' or '1'='1"
    sql = "select id from sales where region = :region and id >= :low"
    assert connector.query(sql, {"region": "HCM", "low": 2}, max_rows=9).rows == ((2,),)
    assert connector.query(sql, {"region": trick, "low": 0}, max_rows=9).rows == ()
    streamed = list(connector.stream(sql, {"region": "HCM", "low": 2}, batch_size=5))
    assert streamed == [[(2,)]]


def test_a_colon_in_a_text_is_no_parameter(connector: Connector) -> None:
    sql = "select '10:30' as t, id from sales where id = :id"
    assert connector.query(sql, {"id": 1}, max_rows=1).rows == (("10:30", 1),)


# --- read-only ------------------------------------------------------------------------------------

WRITES = [
    "insert into sales values ('X', 5, null, null)",
    "update sales set note = 'x'",
    "delete from sales",
    "drop table sales",
    "create table other (id integer)",
    "create temp table other as select 1 as id",
    "alter table sales add column x integer",
    "insert into sales values ('X', 5, null, null) returning id",
    "with x as (select 1 as id) delete from sales where id in (select id from x)",
    "with x as (select 1 as id) insert into sales select 'X', id, null, null from x",
    "select 1; delete from sales",
    "select 1; select 2",
    "/* select */ delete from sales",
    "-- select\ndelete from sales",
    "begin",
    "commit",
    "vacuum",
    "checkpoint",
    "pragma user_version = 7",
    "pragma enable_profiling",
    "set threads = 1",
    "reset threads",
    "install httpfs",
    "load httpfs",
    "copy sales to '{folder}/stolen.csv'",
    "copy (select * from sales) to '{folder}/stolen.csv' (format csv)",
    "export database '{folder}/stolen'",
    "attach '{folder}/stolen.db' as other",
    "detach main",
    "call pragma_version()",
    "explain analyze delete from sales",
    "",
    "  ",
]


@pytest.mark.parametrize("sql", WRITES)
def test_anything_but_one_select_is_refused(connector: Connector, tmp_path: Path, sql: str) -> None:
    """Refused by the harness as a usage error, not only by the database."""
    text = sql.format(folder=tmp_path)
    before = sorted(path.name for path in tmp_path.iterdir())
    with pytest.raises(ConfigError):
        connector.query(text, max_rows=5)
    with pytest.raises(ConfigError):
        list(connector.stream(text, batch_size=5))
    with pytest.raises(ConfigError):
        connector.execute(text)
    assert count(connector) == 3
    after = {path.name for path in tmp_path.iterdir()} - {"source.duckdb.wal"}
    assert after == set(before)


def test_execute_is_refused_even_for_a_select(connector: Connector) -> None:
    with pytest.raises(ConfigError, match="read-only"):
        connector.execute("select 1")


def test_words_in_texts_are_no_writes(connector: Connector) -> None:
    sql = "with x as (select 'drop; delete' as t) select t, 'it''s an update' as u from x -- drop"
    assert connector.query(sql, max_rows=1).rows == (("drop; delete", "it's an update"),)


# --- structure and errors -------------------------------------------------------------------------


def test_describe_names_types_nulls_and_keys(opened: tuple[Connector, str]) -> None:
    connector, schema = opened
    columns = connector.describe(schema, "sales")
    assert [(c.name, c.nullable, c.primary_key) for c in columns] == [
        ("region", False, True),
        ("id", False, True),
        ("note", True, False),
        ("paid", True, False),
    ]
    assert all(c.physical_type == c.physical_type.lower() != "" for c in columns)


def test_relations_are_sorted_and_include_views(opened: tuple[Connector, str]) -> None:
    connector, schema = opened
    assert list(connector.list_relations(schema)) == ["big", "sales"]


def test_a_failing_query_is_an_infrastructure_error(connector: Connector) -> None:
    with pytest.raises(InfrastructureError, match="legacy"):
        connector.query("select * from no_such_table", max_rows=1)
    with pytest.raises(InfrastructureError, match="legacy"):
        list(connector.stream("select * from no_such_table", batch_size=1))


# --- the reference engine, which also writes ------------------------------------------------------


def writable(path: Path) -> Any:
    return load("connectors", "duckdb")(
        name="target", url=f"duckdb:///{path}", dialect="duckdb", read_only=False
    )


VALUES: list[tuple[str, Any]] = [
    ("bigint", 9223372036854775807),
    ("decimal(38,10)", Decimal("1234567890123456789012345678.0123456789")),
    ("decimal(18,2)", Decimal("-0.01")),
    ("varchar", "Tết 'x'\n\"y\" "),
    ("boolean", False),
    ("date", dt.date(9999, 12, 31)),
    ("time", dt.time(23, 59, 59)),
    ("timestamp", dt.datetime(1, 1, 1, 0, 0, 0, 1)),
    ("blob", b"\x00\xff"),
]


@pytest.mark.parametrize(("kind", "value"), VALUES, ids=[kind for kind, _ in VALUES])
def test_duckdb_writes_and_reads_the_same_value(tmp_path: Path, kind: str, value: Any) -> None:
    target = writable(tmp_path / "new" / "target.duckdb")
    target.execute(f"create table t (v {kind})")
    assert target.insert("t", ["v"], iter([(value,), (None,)])) == 2
    (first, second) = target.query("select v from t", max_rows=5).rows
    assert (first, type(first[0]), second) == ((value,), type(value), (None,))
    target.close()


def test_duckdb_insert_takes_columns_by_name(tmp_path: Path) -> None:
    target = writable(tmp_path / "target.duckdb")
    target.execute("create table t (a integer, b integer, c integer)")
    assert target.insert("t", ["c", "a"], [(3, 1)]) == 1
    assert target.insert("t", ["a"], []) == 0
    assert target.query("select * from t", max_rows=5).rows == ((1, None, 3),)
    target.close()


def test_duckdb_transaction_keeps_all_or_nothing(tmp_path: Path) -> None:
    target = writable(tmp_path / "target.duckdb")
    target.execute("create table t (a integer)")
    with pytest.raises(ZeroDivisionError), target.transaction():
        target.execute("create table other (a integer)")
        target.insert("t", ["a"], [(1,)])
        assert target.query("select * from t", max_rows=5).rows == ((1,),)
        raise ZeroDivisionError
    assert target.list_relations("main") == ["t"]
    assert target.query("select * from t", max_rows=5).rows == ()
    with target.transaction():
        target.insert("t", ["a"], [(2,)])
    target.close()
    again = writable(tmp_path / "target.duckdb")
    assert again.query("select * from t", max_rows=5).rows == ((2,),)
    again.close()


def test_duckdb_reading_never_creates_a_file(tmp_path: Path) -> None:
    """A wrong path must not look like an empty source."""
    path = tmp_path / "missing.duckdb"
    with pytest.raises(InfrastructureError, match="legacy"):
        load("connectors", "duckdb")(name="legacy", url=f"duckdb:///{path}", dialect="duckdb")
    assert not path.exists()


def test_duckdb_refuses_another_scheme() -> None:
    with pytest.raises(ConfigError):
        load("connectors", "duckdb")(name="legacy", url="sqlite:///x.db", dialect="duckdb")


@pytest.mark.parametrize(
    "sql",
    ["select * from read_text('{file}')", "select * from '{file}'"],
)
def test_duckdb_source_cannot_read_other_files(tmp_path: Path, sql: str) -> None:
    secret = tmp_path / "other.csv"
    secret.write_text("word\nkanari\n", encoding="utf-8")
    connector = load("connectors", "duckdb")(
        name="legacy", url=duckdb_file(tmp_path), dialect="duckdb", read_only=True
    )
    with pytest.raises((ConfigError, InfrastructureError)) as caught:
        connector.query(sql.format(file=secret), max_rows=5)
    assert "kanari" not in str(caught.value)
    connector.close()
