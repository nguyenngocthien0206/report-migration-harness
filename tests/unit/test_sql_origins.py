"""Which input columns end up in an output column: what an agent may see follows from it."""

from __future__ import annotations

import pytest

from harness.core.sql.origins import Flow, origins
from harness.errors import CheckFailedError

INPUTS = {
    "people": ("id", "name", "city"),
    "orders": ("order_id", "person_id", "amount"),
    "archive": ("id", "name", "city"),
}
KEYS = {"people": ("id",), "orders": ("order_id",)}
PEOPLE = {"people.id", "people.name", "people.city"}
CITY = {"people.city"}
CITY_ID = {"people.city", "people.id"}
ORDER = {"orders.amount", "orders.order_id"}


def carried(sql: str, column: str = "x") -> set[str]:
    return {f"{alias}.{name}" for alias, name in origins(sql, INPUTS, KEYS)[column].columns}


def equal(sql: str, column: str = "x") -> set[str]:
    """The columns that the rows show to be equal."""
    pairs = origins(sql, INPUTS, KEYS)[column].pairs
    return {" = ".join(f"{alias}.{name}" for alias, name in pair) for pair in pairs}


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
            {"orders.amount"},
        ),
        ("select 'a' as x from people", set()),
        ("select count(name) as x from people", set()),
        ("select count(distinct name) as x from people", set()),
        ("select name is not null as x from people", set()),
        ("select count(*) over (partition by name) as x from people", set()),
        # A rank among 1, 2, 3 is the value.
        ("select dense_rank() over (order by id) as x from people", {"people.id"}),
        (
            "select rank() over (partition by city order by name) as x from people",
            {"people.name"},
        ),
        ("select sum(amount) over (order by order_id) as x from orders", ORDER),
        # Without a strict order, the number of a row is the place where it is stored.
        ("select row_number() over () as x from people", PEOPLE),
        ("select row_number() over (order by city) as x from people", PEOPLE),
        ("select lag(city) over (order by city) as x from people", PEOPLE),
        (
            "select sum(1) over (order by city rows between unbounded preceding and current row) "
            "as x from people",
            PEOPLE,
        ),
        # Groups are stored in the order of their key.
        (
            "with a as (select id from people group by id) "
            "select row_number() over (order by 1) as x from a",
            {"people.id"},
        ),
        ("select city, row_number() over (order by city) as x from people group by city", CITY),
        (
            "with a as (select distinct id from people) select row_number() over () as x from a",
            PEOPLE,
        ),
        ("select 1 as x from people limit 1", PEOPLE),
        # The first row of several: which one that is follows from the place, or from the key.
        (
            "with a as (select city, row_number() over (partition by city order by city) as n "
            "from people) select city as x from a where n = 1",
            PEOPLE,
        ),
        (
            "with a as (select city, row_number() over (partition by city order by name, id) as n "
            "from people) select city as x from a where n = 1",
            PEOPLE,
        ),
        (
            "with a as (select city, row_number() over (partition by id order by city) as n "
            "from people) select city as x from a where n = 1",
            CITY,
        ),
        # The key of the groups, and the key of a join is that of both sides.
        (
            "with a as (select city, count(*) as c from people group by city) "
            "select row_number() over (order by c, city) as x from a",
            CITY,
        ),
        (
            "select row_number() over (order by o.order_id) as x from orders o "
            "join people p on p.id = o.person_id",
            PEOPLE | {"orders.order_id", "orders.person_id", "orders.amount"},
        ),
        (
            "select row_number() over (partition by p.id order by o.order_id) as x from orders o "
            "join people p on p.id = o.person_id",
            {"orders.order_id"},
        ),
        # One bit for every pair of keys is a whole sort.
        (
            "with s as (select a.id as i, b.id as j, a.city, row_number() over (partition by "
            "a.city, b.city order by a.city) as n from people a join people b on a.city <> b.city)"
            " select count(*) as x from s where n = 1 group by city",
            PEOPLE,
        ),
        # The same input twice: its key counts for each side.
        (
            "select row_number() over (order by a.id) as x from people a join people b "
            "on a.city = b.city",
            PEOPLE,
        ),
        # A count of what is left after a comparison tells the value.
        ("select nullif(id, 152) is null as x from people", {"people.id"}),
        ("select count(nullif(id, 152)) as x from people", {"people.id"}),
        ("select count(case when id = 152 then 1 end) as x from people", {"people.id"}),
        ("select count(case when city = 'A' then name end) as x from people", {"people.city"}),
        # The rows that are there tell that the condition held.
        ("select city as x from people where name = 'A'", {"people.city", "people.name"}),
        ("select 1 as x from people where name = 'A'", {"people.name"}),
        ("select 1 as x from people group by city having max(name) > 'A'", {"people.name"}),
        ("select city as x from people order by name limit 1", {"people.city", "people.name"}),
        # A table keeps the order in which it was written, and the place of a row is a rank.
        ("select city as x from people order by name", {"people.city", "people.name"}),
        ("select city as x, name as y from people order by y", {"people.city", "people.name"}),
        ("select city as x, name as y from people order by 2", {"people.city", "people.name"}),
        ("select city as x, id as y from people order by -id", {"people.city", "people.id"}),
        # A name after `order by` is the alias, also when the input has such a column.
        ("select 1 as x, name as city from people order by city", {"people.name"}),
        (
            "(select city as x, name as y from people) union all "
            "(select city as x, name as y from archive) order by y limit 1",
            {"people.city", "people.name", "archive.city", "archive.name"},
        ),
        ("select 1 as x from people order by city limit (select max(id) from people)", CITY_ID),
        # An expression that puts rows together labels them. A column does not.
        ("select count(*) as x from people group by name", set()),
        ("select count(*) as x from people group by id > 100", {"people.id"}),
        ("select count(*) as x from people group by rollup (city)", {"people.city"}),
        ("select count(*) as x, id > 100 as y from people group by y", {"people.id"}),
        (
            "select count(*) over (partition by case when id = 152 then 0 else 1 end) as x "
            "from people",
            {"people.id"},
        ),
        (
            "with a as (select case when id = 152 then 0 else 1 end as k from people) "
            "select count(*) as x from a group by k",
            {"people.id"},
        ),
        (
            "with a as (select order_id as v from orders union all select id as v from people) "
            "select count(*) over (partition by v) as x from a",
            {"orders.order_id", "people.id"},
        ),
        ("select count(*) as x from (select distinct id > 1 as k from people) as a", {"people.id"}),
        ("select count(*) as x from (select distinct id from people) as a", set()),
        (
            "select count(*) as x from (select id > 1 as k from people union select 1 as k "
            "from archive) as a",
            {"people.id"},
        ),
        (
            "with a as (select 1 as n from people where name = 'A') select count(*) as x from a "
            "cross join orders",
            {"people.name"},
        ),
        (
            "select d.digit as x from people as p join (values ('1'), ('2')) as d(digit) "
            "on d.digit = substring(p.name, 1, 1)",
            {"people.name"},
        ),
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
        # Columns renamed by their place.
        ("select t.x as x from (select city, name from people) as t(y, x)", {"people.name"}),
        ("with a(y, x) as (select city, name from people) select x from a", {"people.name"}),
        ("select coalesce(count(name), max(name)) as x from people", {"people.name"}),
        ("select name as a, a as x from people", {"people.name"}),
    ],
)
def test_the_columns_behind_a_column(sql: str, expected: set[str]) -> None:
    assert carried(sql) == expected


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        (
            "select o.amount as x from orders o join people p on p.id = o.person_id",
            {"orders.person_id = people.id"},
        ),
        ("select 1 as x from people where name = city", {"people.city = people.name"}),
        ("select 1 as x from people join archive using (id)", {"archive.id = people.id"}),
        (
            "with a as (select id as k from people) select 1 as x from orders o "
            "left join a on (o.person_id = a.k)",
            {"orders.person_id = people.id"},
        ),
        ("select 1 as x from people where name = 'A'", set()),
    ],
)
def test_two_equal_columns_are_a_pair(sql: str, expected: set[str]) -> None:
    """Whoever asks decides whether one of them is more sensitive."""
    assert equal(sql) == expected


def test_a_star_gives_every_column() -> None:
    found = origins("select * from people", INPUTS)
    assert found == {name: Flow(frozenset({("people", name)})) for name in INPUTS["people"]}


def test_a_star_of_a_cte_keeps_the_names_of_the_cte() -> None:
    sql = "with a as (select name as city, id from people) select * from a"
    assert origins(sql, INPUTS, KEYS) == {
        "city": Flow(frozenset({("people", "name")})),
        "id": Flow(frozenset({("people", "id")})),
    }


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
        "select t.city as x from people as t(id, city, name)",  # renamed by place
        "select o.amount as x from orders o join archive a using (nowhere)",
        "select rank() over w as x from people window w as (order by name)",
        # A join inside another one.
        "select 1 as x from (people p join orders o on p.id = o.person_id)",
        "select 1 as x from people p join orders o join archive a on a.id = o.order_id "
        "on p.id = o.person_id",
        "select 1 as x from (people) as p",
        "select 1 as x from people tablesample (10 percent)",
    ],
)
def test_what_is_not_clear_is_said(sql: str) -> None:
    with pytest.raises(CheckFailedError):
        origins(sql, INPUTS, KEYS)
