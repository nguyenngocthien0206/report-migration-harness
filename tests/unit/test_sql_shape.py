"""The shape of a dataset (`report-layer`, `harness.core.sql.shape`).

A tool with a query builder of its own gets a shape instead of a SELECT. A shape that leaves
something out gives other numbers without an error, so everything that a shape cannot say must give
none.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "report"))

from report_support import PORT, Change, Spec, compiled, create_mart  # noqa: E402

from harness.core.sql.shape import Field, Shape, shape_of  # noqa: E402


def shape(sql: str) -> Shape | None:
    return shape_of(sql, "duckdb", "t")


def simple(sql: str) -> Shape:
    found = shape(sql)
    assert found is not None
    return found


# --- queries with a shape -------------------------------------------------------------------------


def test_columns_keep_their_names_and_what_they_read() -> None:
    found = simple("select store, s.revenue as money from marts.sales as s")
    assert dict(found.fields) == {"store": Field("store"), "money": Field("revenue")}
    assert list(found.fields) == ["store", "money"], "in the order of the query"
    assert (found.condition, found.order, found.grouped) == (None, (), False)


def test_sums_by_every_plain_column() -> None:
    found = simple(
        "select store, sum(revenue) as revenue, min(sold_on) as first, max(sold_on) as last"
        " from sales group by store"
    )
    assert dict(found.fields) == {
        "store": Field("store"),
        "revenue": Field("revenue", "sum"),
        "first": Field("sold_on", "min"),
        "last": Field("sold_on", "max"),
    }
    assert found.grouped


@pytest.mark.parametrize(
    ("sql", "grouped"),
    [
        ("select store from sales", False),
        ("select distinct store from sales", True),
        ("select store from sales group by store", True),
        ("select sum(revenue) as revenue from sales", True),
    ],
)
def test_a_shape_says_when_rows_are_made_one(sql: str, grouped: bool) -> None:
    """A second aggregation over grouped rows is another number."""
    assert simple(sql).grouped is grouped


def test_the_order_has_its_direction() -> None:
    found = simple("select store, sold_on from sales order by sold_on desc, store")
    assert found.order == (("sold_on", True), ("store", False))


@pytest.mark.parametrize(
    "where",
    [
        "quantity > 3",
        "quantity > 5 or store = 'Đà Nẵng'",
        "s.sold_on between date '2026-01-01' and date '2026-02-28' and not s.quantity = 4",
        "store in ('Hà Nội', 'shape_table') and (revenue is not null or cost = 0)",
        "coalesce(revenue, 0) >= 0",
    ],
)
def test_the_condition_keeps_the_same_rows(where: str) -> None:
    """Judged by running it, next to another relation that has the same columns."""
    relation = "dev_marts.mart_sample_sales"
    found = simple(f"select store from {relation} as s where {where}")  # noqa: S608
    assert found.condition is not None
    with duckdb.connect() as connection:
        create_mart(connection)
        wanted = connection.execute(
            f"select count(*), sum(quantity) from {relation} as s where {where}"  # noqa: S608
        ).fetchone()
        given = connection.execute(
            f"select count(*), sum(t.quantity) from {relation} as t"  # noqa: S608
            " cross join (select 0 as quantity, 'x' as store, 0 as revenue, 0 as cost,"
            f" current_date as sold_on) as other where {found.condition}"
        ).fetchone()
    assert wanted is not None
    assert wanted[0] not in (0, 6), "the condition must keep some rows and drop some"
    assert given == wanted


# --- queries without a shape ----------------------------------------------------------------------

NO_SHAPE = {
    "a join": "select s.store, r.name from sales as s join stores as r on s.store = r.store",
    "a comma join": "select s.store from sales as s, stores as r",
    "having": "select store, sum(revenue) as r from sales group by store having sum(revenue) > 0",
    "limit": "select store from sales order by store limit 3",
    "offset": "select store from sales order by store offset 3",
    "qualify": "select store from sales qualify row_number() over (order by store) = 1",
    "a window": "select store, sum(revenue) over (partition by store) as r from sales",
    "a computed column": "select store, revenue * 2 as twice from sales",
    "a cast": "select cast(sold_on as varchar) as day from sales",
    "a literal": "select store, 1 as one from sales",
    "a function": "select upper(store) as store from sales",
    "a case": "select case when quantity > 1 then store end as store from sales",
    "a sum of an expression": "select sum(quantity * cost) as total from sales",
    "a sum of two sums": "select sum(quantity) + sum(cost) as total from sales",
    "a distinct sum": "select sum(distinct quantity) as total from sales",
    "a filtered sum": "select sum(quantity) filter (where cost > 0) as total from sales",
    "a count": "select count(store) as stores from sales",
    "a count of rows": "select count(*) as n from sales",
    "an average": "select avg(revenue) as revenue from sales",
    "a key that is not shown": "select sum(revenue) as r from sales group by store",
    "a computed key": (
        "select store, sum(revenue) as r from sales group by store, date_trunc('month', sold_on)"
    ),
    "rollup": "select store, sum(revenue) as r from sales group by rollup (store)",
    "grouping sets": "select store, sum(revenue) as r from sales group by grouping sets ((store))",
    "a key and rollup": (
        "select store, town, sum(revenue) as r from sales group by store, rollup (town)"
    ),
    "a union": "select store from sales union all select store from sales",
    "a common table": "with s as (select * from sales) select store from s",
    "a subquery": "select store from (select store from sales) as s",
    "a condition on a subquery": (
        "select store from sales where revenue > (select avg(revenue) from sales)"
    ),
    "exists": "select store from sales as s where exists (select 1 from stores as r)",
    "in a query": "select store from sales where store in (select store from stores)",
    "every column": "select * from sales",
    "every column of one table": "select s.* from sales as s",
    "distinct on": "select distinct on (store) store, revenue from sales",
    "no table": "select 1 as one",
}


@pytest.mark.parametrize("name", NO_SHAPE)
def test_a_query_that_does_more_has_no_shape(name: str) -> None:
    assert shape(NO_SHAPE[name]) is None


@pytest.mark.parametrize(
    "sql",
    [
        "select store, revenue from sales order by quantity desc",  # not selected
        "select store, revenue as money from sales order by revenue desc",  # under its old name
        "select store, revenue from sales order by quantity * cost desc",
    ],
)
def test_an_order_is_never_lost(sql: str) -> None:
    """The order by a column that the shape does not name cannot be kept by its reader."""
    found = shape(sql)
    assert found is None or {name for name, _ in found.order} <= set(found.fields)
    assert found is None or found.order


# --- the shape of a dataset -----------------------------------------------------------------------


def reading(sql: str) -> Change:
    """A first block that reads another dataset."""

    def change(spec: Spec) -> None:
        spec["datasets"].append({"name": "extra", "from": PORT, "select": sql})
        spec["pages"][0]["blocks"].append({"type": "table", "name": "extra", "dataset": "extra"})

    return change


def test_a_dataset_has_the_shape_of_its_query() -> None:
    found = compiled().dataset("sales").shape
    assert found is not None
    names = ("sold_on", "store", "channel", "quantity", "revenue", "cost")
    assert dict(found.fields) == {name: Field(name) for name in names}
    assert not found.grouped


def test_the_condition_of_a_dataset_holds_the_marks_of_its_parameters() -> None:
    """A value written into the condition would freeze the choice of the reader."""
    found = compiled(parameters={"until": "2026-03-31", "min_quantity": 4}).dataset("sales").shape
    assert found is not None
    assert found.condition is not None
    assert "__param_until__" in found.condition
    assert "__param_min_quantity__" in found.condition
    assert "2026-03-31" not in found.condition
    assert found.condition.count("${TABLE}.") == 2


def test_a_dataset_without_a_condition_has_none() -> None:
    found = compiled().dataset("days").shape
    assert found is not None
    assert (found.condition, found.grouped) == (None, True)


@pytest.mark.parametrize(
    "sql",
    [
        "select store, quantity * 2 as twice from sample_sales",
        "select store, sum(revenue) as r from sample_sales group by store having sum(revenue) > 0",
        "select store, sold_on from sample_sales order by store, sold_on limit 3",
        "select a.store from sample_sales as a join sample_sales as b on a.store = b.store",
    ],
)
def test_a_dataset_that_does_more_has_no_shape(sql: str) -> None:
    job = compiled(reading(sql))
    assert job.dataset("extra").shape is None
    assert job.dataset("sales").shape is not None, "the others keep theirs"


def test_a_condition_on_a_new_name_of_a_column_reads_the_column() -> None:
    """The relation has `revenue` and no `money`, so `${TABLE}.money` would not run."""
    job = compiled(reading("select store, revenue as money from sample_sales where money > 3"))
    found = job.dataset("extra").shape
    assert found is None or "money" not in str(found.condition)
