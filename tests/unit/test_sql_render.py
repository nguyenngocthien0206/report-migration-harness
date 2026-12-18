"""`render_sql`: aliases rewritten through the AST, `:business_timezone` as a literal, overrides.

Solved when (canonical-sql): the rendered SQL holds the declared zone as a literal (D-047).
SPEC 5.6: renderers rewrite aliases to physical relations through the AST, never with string
replacement.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
import sqlglot
from sqlglot import exp

from harness.core.sql import render_sql
from harness.errors import CheckFailedError

DIALECTS = ("duckdb", "databricks", "fabric", "snowflake", "bigquery", "clickhouse")
ZONE = "Asia/Ho_Chi_Minh"


def tables(sql: str, dialect: str) -> list[tuple[str, str, str]]:
    """Return (catalog, schema, name) of every table in rendered SQL, CTE references included."""
    tree = sqlglot.parse_one(sql, read=dialect)
    return sorted((t.catalog, t.db, t.name) for t in tree.find_all(exp.Table))


def columns(sql: str, dialect: str) -> list[str]:
    return sorted(c.name for c in sqlglot.parse_one(sql, read=dialect).find_all(exp.Column))


# --- Aliases ----------------------------------------------------------------------------------


@pytest.mark.parametrize("dialect", DIALECTS)
def test_alias_becomes_the_relation_name(dialect: str) -> None:
    sql = render_sql(
        "select order_id from orders", dialect, relations={"orders": "dev.marts.stg_orders"}
    )
    assert tables(sql, dialect) == [("dev", "marts", "stg_orders")]


def test_column_named_like_an_alias_stays_a_column() -> None:
    sql = render_sql(
        "select orders, orders_total from orders where orders > 1",
        "databricks",
        relations={"orders": "dev.marts.stg_orders"},
    )
    assert tables(sql, "databricks") == [("dev", "marts", "stg_orders")]
    assert columns(sql, "databricks") == ["orders", "orders", "orders_total"]


def test_string_literal_equal_to_an_alias_stays() -> None:
    sql = render_sql(
        "select order_id from orders where channel = 'orders'",
        "snowflake",
        relations={"orders": "dev.marts.stg_orders"},
    )
    assert "'orders'" in sql
    assert tables(sql, "snowflake") == [("dev", "marts", "stg_orders")]


def test_cte_names_stay_and_only_aliases_are_rewritten() -> None:
    sql = render_sql(
        "with by_region as (select region, count(*) as n from orders group by region)\n"
        "select b.region, b.n, c.customer_name from by_region as b"
        " join customers as c on b.region = c.region",
        "databricks",
        relations={"orders": "dev.marts.stg_orders", "customers": "dev.marts.dim_customer"},
    )
    assert tables(sql, "databricks") == [
        ("", "", "by_region"),
        ("dev", "marts", "dim_customer"),
        ("dev", "marts", "stg_orders"),
    ]


def test_alias_without_a_relation_is_kept() -> None:
    sql = render_sql("select order_id from orders", "snowflake")
    assert tables(sql, "snowflake") == [("", "", "orders")]


def test_qualified_columns_still_resolve_on_the_reference_engine() -> None:
    duckdb = pytest.importorskip("duckdb")
    connection = duckdb.connect(":memory:")
    connection.execute("create schema marts")
    connection.execute("create table marts.stg_orders (order_id integer, orders integer)")
    connection.execute("insert into marts.stg_orders values (1, 5), (2, 0), (3, 7)")
    sql = render_sql(
        "select orders.order_id, orders.orders as order_lines from orders"
        " where orders.orders > 1 order by orders.order_id",
        "duckdb",
        relations={"orders": "marts.stg_orders"},
    )
    assert connection.execute(sql).fetchall() == [(1, 5), (3, 7)]


# --- :business_timezone -----------------------------------------------------------------------


@pytest.mark.parametrize("dialect", DIALECTS)
def test_business_timezone_is_written_as_a_literal(dialect: str) -> None:
    sql = render_sql(
        "select :business_timezone as zone from orders", dialect, business_timezone=ZONE
    )
    assert f"'{ZONE}'" in sql
    assert "business_timezone" not in sql
    tree = sqlglot.parse_one(sql, read=dialect)
    assert not list(tree.find_all(exp.Placeholder))
    assert [lit.this for lit in tree.find_all(exp.Literal) if lit.is_string] == [ZONE]


def test_business_timezone_inside_a_function_on_the_reference_engine() -> None:
    sql = render_sql(
        "select format_year_month(to_local(ordered_at, :business_timezone)) as report_month"
        " from orders",
        "duckdb",
        business_timezone=ZONE,
    )
    assert f"'{ZONE}'" in sql
    assert ":business_timezone" not in sql


def test_render_refuses_business_timezone_without_a_zone() -> None:
    with pytest.raises(CheckFailedError, match="business_timezone"):
        render_sql("select to_local(ordered_at, :business_timezone) as t from orders", "duckdb")


def test_a_zone_is_not_needed_when_the_sql_does_not_use_it() -> None:
    sql = render_sql("select order_id from orders", "duckdb")
    assert "order_id" in sql


# --- Overrides --------------------------------------------------------------------------------


def test_override_replaces_the_translation_with_rendered_arguments() -> None:
    sql = render_sql(
        "select safe_divide(coalesce(amount, 0), quantity) as unit_price from orders",
        "snowflake",
        overrides={"safe_divide": "DIV0NULL({0}, {1})"},
    )
    assert "div0null(coalesce(amount, 0), quantity)" in sql.lower()
    assert "safe_divide" not in sql.lower()


def test_nested_overrides_see_arguments_already_rendered() -> None:
    sql = render_sql(
        "select safe_divide(safe_divide(a, b), c) as x from orders",
        "snowflake",
        overrides={"safe_divide": "DIV0NULL({0}, {1})"},
    )
    assert "div0null(div0null(a, b), c)" in sql.lower()


def test_override_sees_rewritten_aliases_and_zone_literals() -> None:
    sql = render_sql(
        "select to_local(orders.ordered_at, :business_timezone) as t from orders",
        "databricks",
        relations={"orders": "dev.marts.stg_orders"},
        business_timezone=ZONE,
        overrides={"to_local": "from_utc_timestamp({0}, {1})"},
    )
    assert "from_utc_timestamp(" in sql.lower()
    assert f"'{ZONE}')" in sql
    assert tables(sql, "databricks") == [("dev", "marts", "stg_orders")]


def test_without_override_no_override_text_appears() -> None:
    sql = render_sql("select safe_divide(a, b) as x from orders", "snowflake")
    assert "div0null" not in sql.lower()


# --- Output in the platform dialect -----------------------------------------------------------

BROAD = """
with paid as (
    select o.order_id, o.region, cast(o.amount as number(18, 2)) as amount,
           cast(o.ordered_at as date) as order_date, cast(o.code as string) as code,
           cast(o.qty as integer) as qty, cast(o.flag as boolean) as flag,
           cast(o.loaded as timestamp) as loaded
    from orders as o
    where o.status <> 'cancelled' and not o.is_deleted
)
select region, sum(amount) as total, count(*) as n,
       row_number() over (order by region) as rn,
       case when sum(amount) > 0 then 'positive' else 'other' end as sign
from paid
group by region
having count(*) > 0
order by region
limit 10
"""


@pytest.mark.parametrize("dialect", DIALECTS)
def test_output_parses_again_in_the_target_dialect(dialect: str) -> None:
    sql = render_sql(BROAD, dialect, relations={"orders": "dev.marts.stg_orders"})
    statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    assert len(statements) == 1
    assert isinstance(statements[0], exp.Query)


@pytest.mark.parametrize("dialect", DIALECTS)
def test_render_is_deterministic(dialect: str) -> None:
    first = render_sql(BROAD, dialect, relations={"orders": "x.y.z"})
    assert all(render_sql(BROAD, dialect, relations={"orders": "x.y.z"}) == first for _ in range(3))


def test_number_cast_keeps_precision_and_scale_on_the_reference_engine() -> None:
    duckdb = pytest.importorskip("duckdb")
    sql = render_sql("select cast(amount as number(18, 2)) as amount from orders", "duckdb")
    connection = duckdb.connect(":memory:")
    connection.execute("create table orders as select '12.345'::varchar as amount")
    row: Any = connection.execute(sql).fetchone()
    assert isinstance(row[0], Decimal)
    assert connection.execute(f"describe {sql}").fetchall()[0][1] == "DECIMAL(18,2)"
