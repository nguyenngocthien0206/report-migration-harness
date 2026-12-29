"""Which input columns end up in an output column: what an agent may see follows from it."""

from __future__ import annotations

import pytest

from harness.core.sql.origins import origins
from harness.errors import CheckFailedError

INPUTS = {
    "people": ("id", "name", "city"),
    "orders": ("order_id", "person_id", "amount"),
    "archive": ("id", "name", "city"),
}


def carried(sql: str, column: str = "x") -> set[str]:
    return {f"{alias}.{name}" for alias, name in origins(sql, INPUTS)[column]}


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("select name as x from people", {"people.name"}),
        ("select p.name as x from people as p", {"people.name"}),
        ("select upper(trim(name)) as x from people", {"people.name"}),
        ("select concat(city, name) as x from people", {"people.city", "people.name"}),
        ("select max(name) as x from people", {"people.name"}),
        ("select case when name = 'A' then 1 else 0 end as x from people", {"people.name"}),
        (
            "select sum(amount) over (partition by person_id) as x from orders",
            {"orders.amount", "orders.person_id"},
        ),
        ("select 'a' as x from people", set()),
        ("select count(name) as x from people", set()),
        ("select count(distinct name) as x from people", set()),
        ("select name is not null as x from people", set()),
        ("select row_number() over (partition by city order by name) as x from people", set()),
        ("select city as x from people where name = 'A'", {"people.city"}),
        (
            "select o.amount as x from orders o join people p on p.id = o.person_id",
            {"orders.amount"},
        ),
        ("with a as (select name as n from people) select n as x from a", {"people.name"}),
        (
            "with a as (select name as n from people), b as (select lower(n) as m from a) "
            "select m as x from b",
            {"people.name"},
        ),
        ("select x from (select name as x from people) as t", {"people.name"}),
        (
            "select city as x from people union all select name as x from archive",
            {"people.city", "archive.name"},
        ),
        (
            "select city as x from people except select name as x from archive",
            {"people.city", "archive.name"},
        ),
        ("select (select max(name) from people) as x from orders", {"people.name"}),
        (
            "select (select max(p.name) from people p where p.id = o.person_id) as x from orders o",
            {"people.name"},
        ),
        (
            "select (select max(concat(p.city, o.amount)) from people p) as x from orders o",
            {"people.city", "orders.amount"},
        ),
        # A CTE with the name of an input hides the input.
        (
            "with archive as (select name as city from people) select city as x from archive",
            {"people.name"},
        ),
        ("with d as (select 1 as n union all select 2 as n) select n as x from d", set()),
        ("select t.x as x from (values (1), (2)) as t(x)", set()),
        ("select coalesce(count(name), max(name)) as x from people", {"people.name"}),
        ("select name as a, a as x from people", {"people.name"}),
    ],
)
def test_the_columns_behind_a_column(sql: str, expected: set[str]) -> None:
    assert carried(sql) == expected


def test_a_star_gives_every_column() -> None:
    found = origins("select * from people", INPUTS)
    assert found == {name: {("people", name)} for name in INPUTS["people"]}


def test_a_star_of_a_cte_keeps_the_names_of_the_cte() -> None:
    sql = "with a as (select name as city, id from people) select * from a"
    assert origins(sql, INPUTS) == {"city": {("people", "name")}, "id": {("people", "id")}}


@pytest.mark.parametrize(
    "sql",
    [
        "select nowhere as x from people",
        "select id as x from people cross join archive",  # which `id`?
        "select x.name from",
        "select name as x, city as x from people",
        "drop table people",
        "select v.x as x from (values ((select max(name) from people))) as v(x)",
        "select v.x as x from people p cross join (values (p.name)) as v(x)",
        "select city as x, id as y from people union all by name select id as y, name as x "
        "from archive",
        "select p as x from people as p",  # a whole row
    ],
)
def test_what_is_not_clear_is_said(sql: str) -> None:
    with pytest.raises(CheckFailedError):
        origins(sql, INPUTS)
