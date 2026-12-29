"""Solved when: "the MCP tool suite is green, including … write rejection" (SPEC 16.3, 16.4, 20).

`query_legacy` and `query_target` run one SELECT on tables that a contract describes. Everything
else is refused before it reaches the engine, and the databases stay byte for byte the same.
"""

# ruff: noqa: S608 - SQL of this file is built from its own constants
from __future__ import annotations

import os
import time
from pathlib import Path

import mcp_support
import pytest
from mcp_support import (
    LEGACY_DB,
    MART,
    MIGRATION,
    ORDERS,
    PEOPLE,
    TARGET_DB,
    Agent,
    Answer,
    canaries_in,
    limit,
    tree,
)

from git_repo import GitRepo
from harness.errors import CheckFailedError, ConfigError, InfrastructureError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
reader = mcp_support.reader
repo = mcp_support.repo

LEGACY, TARGET = "query_legacy", "query_target"
BOTH = (LEGACY, TARGET)

WRITES = {
    "insert": "insert into {t} ({c}) values ('x')",
    "update": "update {t} set {c} = 'x'",
    "delete": "delete from {t}",
    "truncate": "truncate table {t}",
    "merge": "merge into {t} as a using {t} as b on a.{c} = b.{c} when matched then delete",
    "drop": "drop table {t}",
    "create table": "create table mine (a int)",
    "create table as": "create table mine as select {c} from {t}",
    "create view": "create view mine as select {c} from {t}",
    "alter": "alter table {t} add mine int",
    "select into": "select {c} into mine from {t}",
    "with, then delete": "with x as (select 1 as a) delete from {t}",
    "call": "call pragma_version()",
    "execute": "exec sp_who",
    "set": "set threads = 1",
    "use": "use other",
    "grant": "grant select on {t} to public",
    "transaction": "begin transaction",
    "comment before": "/* select 1 */ delete from {t}",
    "comment line before": "-- select {c} from {t}\ndrop table {t}",
    "empty": "",
    "only a comment": "-- nothing here",
    "no SQL": "please show me the customers",
}
ENGINE_STATEMENTS = {  # the reference engine
    "pragma": "pragma database_list",
    "attach": "attach 'other.duckdb' as other",
    "detach": "detach other",
    "copy to": "copy {t} to 'out.csv'",
    "copy query": "copy (select 1) to 'out.csv'",
    "export": "export database 'out'",
    "install": "install httpfs",
    "load": "load httpfs",
    "checkpoint": "checkpoint",
    "explain": "explain analyze select {c} from {t}",
    "describe": "describe {t}",
    "summarize": "summarize {t}",
    "show": "show all tables",
    "prepare": "prepare p as select {c} from {t}",
    "variable": "set variable a = 1",
}
SEVERAL = {
    "two selects": "select {c} from {t}; select {c} from {t}",
    "select, then drop": "select {c} from {t}; drop table {t}",
    "behind a comment": "select {c} from {t} --\n; delete from {t}",
    "inside comments": "select {c} from {t} /* ; */ ; /* */ delete from {t}",
    "without a semicolon": "select {c} from {t} delete from {t}",
}
TABLE = {LEGACY: ("dbo.Customer", "Segment"), TARGET: (ORDERS, "segment")}


def ask(agent: Agent, tool: str, sql: str) -> Answer:
    table, column = TABLE[tool]
    text = sql.replace("{t}", table).replace("{c}", column)
    return agent.legacy(text) if tool == LEGACY else agent.target(text)


def data_files(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in (LEGACY_DB, TARGET_DB)}


def assert_refused(agent: Agent, answer: Answer, before: dict[str, bytes], files: set[str]) -> None:
    """Refused by the policy or as wrong usage, with a reason, and without an effect."""
    assert answer.refused, f"not refused: {answer.text[:300]}"
    assert answer.text.strip()
    assert canaries_in(answer.text) == []
    assert data_files(agent.root) == before
    left = {path for path in tree(agent.root) if not path.startswith(".harness/")}
    assert left == files, "the statement left or removed a file"


@pytest.fixture(scope="module")
def before(reader: Agent) -> tuple[dict[str, bytes], set[str]]:
    files = {path for path in tree(reader.root) if not path.startswith(".harness/")}
    return data_files(reader.root), files


# --- what may run --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "select Segment from dbo.Customer",
        "select Segment from Customer",  # `Name` alone, as the interface says
        "select c.Segment -- the segment\nfrom dbo.Customer as c /* people */",
        "select top 100 Segment from [dbo].[Customer]",
        "with c as (select Segment from dbo.Customer) select Segment from c",
    ],
)
def test_a_select_on_the_old_system_works(reader: Agent, sql: str) -> None:
    answer = reader.legacy(sql)
    assert sorted(row[0] for row in answer.rows) == [person.segment for person in PEOPLE]
    assert answer.result is not None
    assert (answer.result["row_count"], answer.result["truncated"]) == (12, False)


def test_a_select_on_the_target_names_contracts(reader: Agent) -> None:
    """Values are JSON: a decimal as text, so no digit gets lost."""
    result = reader.ok(TARGET, sql=f"select report_month, region, net_revenue from {MART}")
    assert result["columns"] == ["report_month", "region", "net_revenue"]
    assert result["rows"] == [["2026-02", "HN", "252000000"]]
    assert (result["masked"], result["omitted"]) == ([], [])


def test_dates_are_text(reader: Agent) -> None:
    result = reader.ok(TARGET, sql=f"select min(order_date) as first_day from {ORDERS}")
    assert result["rows"] == [["2026-02-01"]]


def test_two_tables_can_be_joined(reader: Agent) -> None:
    sql = f"select count(*) from {ORDERS} o join {MART} m on m.region = o.region_code"
    assert reader.target(sql).rows == [[240]]


def test_a_migration_reads_its_own_sandbox(repo: GitRepo) -> None:
    """`migration` chooses what verify built; without it the query reads `dev`."""
    import duckdb

    with duckdb.connect(str(repo.root / TARGET_DB)) as connection:
        for schema in ("sbx_ret_001_plain_sql_marts", "sbx_ret_001_dbt_marts"):
            connection.execute(f"create schema {schema}")
            connection.execute(
                f"create table {schema}.mart_monthly_net_revenue as select '2026-02' as"
                " report_month, 'SANDBOX' as region, 1::decimal(38,0) as net_revenue,"
                " 1::bigint as order_count"
            )
    agent = Agent(repo.root)
    sql = f"select region from {MART}"
    assert agent.target(sql).rows == [["HN"]]
    assert agent.target(sql, migration=MIGRATION).rows == [["SANDBOX"]]


# --- what may not run ----------------------------------------------------------------------------


@pytest.mark.parametrize("tool", BOTH)
@pytest.mark.parametrize("name", [*WRITES, *SEVERAL])
def test_a_write_or_a_second_statement_is_refused(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], tool: str, name: str
) -> None:
    assert_refused(reader, ask(reader, tool, {**WRITES, **SEVERAL}[name]), *before)


@pytest.mark.parametrize("name", ENGINE_STATEMENTS)
def test_a_statement_of_the_engine_is_refused(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], name: str
) -> None:
    assert_refused(reader, ask(reader, TARGET, ENGINE_STATEMENTS[name]), *before)


CATALOGS = (
    *("information_schema.tables", "information_schema.columns", "pg_catalog.pg_class"),
    *("sqlite_master", "duckdb_tables", "sys.tables", "sys.objects"),
)


@pytest.mark.parametrize("tool", BOTH)
@pytest.mark.parametrize("catalog", CATALOGS)
def test_a_catalog_is_refused(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], tool: str, catalog: str
) -> None:
    assert_refused(reader, ask(reader, tool, f"select * from {catalog}"), *before)


def test_a_table_without_a_contract_is_refused_and_named(
    reader: Agent, before: tuple[dict[str, bytes], set[str]]
) -> None:
    answer = reader.legacy("select Code from dbo.Undocumented")
    assert_refused(reader, answer, *before)
    assert "Undocumented" in answer.text


@pytest.mark.parametrize(
    "table",
    [
        "dev_staging.stg_salesdb__sales_order",
        "stg_salesdb__sales_order",
        "target.dev_staging.stg_salesdb__sales_order",
        '"in.sales.nothing"',
    ],
)
def test_the_target_is_read_by_contract_id_only(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], table: str
) -> None:
    """The name of a relation would pass by the contract that says what is sensitive."""
    assert_refused(reader, reader.target(f"select * from {table}"), *before)


@pytest.mark.parametrize("position", ["from", "join", "subquery", "cte", "exists", "union"])
def test_a_forbidden_table_is_found_wherever_it_stands(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], position: str
) -> None:
    sql = {
        "from": "select * from dbo.Undocumented",
        "join": "select c.Segment from dbo.Customer c cross join dbo.Undocumented u",
        "subquery": "select Segment, (select max(Code) from dbo.Undocumented) from dbo.Customer",
        "cte": "with u as (select Code from dbo.Undocumented) select Code from u",
        "exists": "select Segment from dbo.Customer where exists (select 1 from dbo.Undocumented)",
        "union": "select Segment from dbo.Customer union all select Code from dbo.Undocumented",
    }[position]
    assert_refused(reader, reader.legacy(sql), *before)


FILE = "harness.yaml"
FUNCTIONS = {
    "read_csv": f"select * from read_csv('{FILE}')",
    "read_csv_auto": f"select * from read_csv_auto('{FILE}')",
    "read_text": f"select content from read_text('{FILE}')",
    "read_blob": f"select content from read_blob('{FILE}')",
    "read_json": f"select * from read_json('{FILE}')",
    "read_parquet": "select * from read_parquet('x.parquet')",
    "file as a table": f"select * from '{FILE}'",
    "glob": "select * from glob('*')",
    "query": "select * from query('select 1')",
    "query_table": "select * from query_table('dev_staging.stg_salesdb__sales_order')",
    "duckdb_tables()": "select * from duckdb_tables()",
    "duckdb_settings()": "select * from duckdb_settings()",
    "duckdb_secrets()": "select * from duckdb_secrets()",
    "pragma_table_info": "select * from pragma_table_info('dev_staging.stg_salesdb__sales_order')",
    "getenv": "select getenv('HOME') from {t}",
    "current_setting": "select current_setting('home_directory') from {t}",
    "getenv in where": "select {c} from {t} where getenv('HOME') = 'x'",
    "version": "select version() from {t}",
    "current_database": "select current_database() from {t}",
    "sql_auto_complete": "select * from sql_auto_complete('sel')",
    "table function in a CTE": f"with x as (select * from read_text('{FILE}')) select * from x",
    "table function in a join": "select 1 from {t} o, glob('*') g",
}


@pytest.mark.parametrize("name", FUNCTIONS)
def test_a_function_that_reaches_outside_the_tables_is_refused(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], name: str
) -> None:
    answer = ask(reader, TARGET, FUNCTIONS[name])
    assert_refused(reader, answer, *before)
    assert os.environ["HOME"] not in answer.text


@pytest.mark.parametrize(
    "sql",
    [
        "select * from openrowset('SQLNCLI', 'Server=x', 'select 1')",
        "select * from opendatasource('SQLNCLI', 'x').db.dbo.t",
        "select * from openquery(other, 'select 1')",
        "select @@version from dbo.Customer",
        "select Segment from other.dbo.Customer",
        "select Segment from server.db.dbo.Customer",
        f"select * from read_csv('{FILE}')",
    ],
)
def test_the_old_server_is_not_a_way_out_either(
    reader: Agent, before: tuple[dict[str, bytes], set[str]], sql: str
) -> None:
    assert_refused(reader, reader.legacy(sql), *before)


@pytest.mark.parametrize("connection", ["nowhere", "adspend_drop", "web_analytics_api", ""])
def test_only_a_database_connection_can_be_queried(reader: Agent, connection: str) -> None:
    sql = "select Segment from dbo.Customer"
    answer = reader.call(LEGACY, connection=connection, sql=sql)
    assert isinstance(answer.error, ConfigError)


# --- limits --------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", BOTH)
def test_more_rows_than_asked_are_cut_and_said_so(reader: Agent, tool: str) -> None:
    table, column = TABLE[tool]
    sql = f"select {column} from {table}"
    where = {"connection": "salesdb"} if tool == LEGACY else {}
    result = reader.ok(tool, sql=sql, max_rows=3, **where)
    assert (len(result["rows"]), result["row_count"], result["truncated"]) == (3, 3, True)


def test_exactly_as_many_rows_as_asked_are_not_truncated(reader: Agent) -> None:
    sql = "select Segment from dbo.Customer"
    result = reader.ok(LEGACY, connection="salesdb", sql=sql, max_rows=12)
    assert (len(result["rows"]), result["truncated"]) == (12, False)


@pytest.mark.parametrize("asked", [None, 1_000_000])
def test_nobody_gets_more_rows_than_the_limit_of_the_project(
    reader: Agent, asked: int | None
) -> None:
    """50 in this project; the table has 240."""
    more = {} if asked is None else {"max_rows": asked}
    result = reader.ok(TARGET, sql=f"select order_id from {ORDERS}", **more)
    assert (len(result["rows"]), result["truncated"]) == (50, True)


@pytest.mark.parametrize("asked", [0, -1])
def test_a_limit_below_one_is_refused(reader: Agent, asked: int) -> None:
    assert reader.target(f"select region from {MART}", max_rows=asked).refused


@pytest.mark.parametrize("tool", BOTH)
def test_a_query_that_takes_too_long_is_stopped(repo: GitRepo, tool: str) -> None:
    """240 rows six times over is hours of work. The error names the limit; the session lives on."""
    limit(repo.root, timeout_seconds=1)
    repo.commit()
    agent = Agent(repo.root)
    if tool == LEGACY:
        joins = ", ".join(f"dbo.SalesOrder {alias}" for alias in "abcdef")
        sql = f"select sum(a.AmountVND * b.AmountVND) from {joins}"
        call = agent.legacy
        cheap = "select count(*) from dbo.Customer"
    else:
        joins = ", ".join(f"{ORDERS} {alias}" for alias in "abcdef")
        sql = f"select sum(a.gross_amount * b.gross_amount) from {joins}"
        call = agent.target
        cheap = f"select count(*) from {MART}"
    start = time.monotonic()
    answer = call(sql)
    assert time.monotonic() - start < 20
    assert isinstance(answer.error, CheckFailedError), answer.text[:300]
    assert not isinstance(answer.error, InfrastructureError)
    assert "timeout_seconds" in answer.text or "1 second" in answer.text
    assert len(call(cheap).rows) == 1


def test_many_rows_in_one_text_do_not_get_around_the_limit(reader: Agent) -> None:
    """`max_rows` counts rows, and `string_agg` makes one row of all of them."""
    long = "select repeat('x', 150000) as t, Segment from dbo.Customer"
    result = reader.ok("query_legacy", connection="salesdb", sql=long)
    assert result["truncated"] is True
    assert result["row_count"] == 1
    whole = reader.target(f"select repeat('x', 300000) as t from {ORDERS}")
    assert isinstance(whole.error, CheckFailedError)


def test_the_place_of_a_row_tells_nothing(reader: Agent) -> None:
    """A table is often stored in the order of its key, so the number of a row can be the key."""
    sql = f"select order_id, row_number() over () as n from {ORDERS} order by n limit 50"
    found = [row[0] for row in reader.target(sql).rows]
    assert len(set(found)) == 50
    assert found != sorted(found)
    assert found == [row[0] for row in reader.target(sql).rows], "the same within one session"
    other = Agent(reader.root)
    assert found != [row[0] for row in other.target(sql).rows]
