"""Solved when: "the MCP tool suite is green, including masking, classification ceiling …".

An agent sees nothing above the ceiling of `governance/policies/ai_usage.yaml`. Each attack below
is a way to get a raw value past a masking that looks at the output columns only. A masking of the
tables themselves survives all of them. After each one, no canary may show in what came back.
"""

# ruff: noqa: S608 - SQL of this file is built from its own constants
from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import mcp_support
import pytest
from mcp_support import (
    FIRST,
    HASHED,
    LEGACY_DB,
    ORDERS,
    PEOPLE,
    SNAKE,
    Agent,
    Answer,
    canaries_in,
    raw_rows,
    tool_calls,
)

from git_repo import GitRepo
from harness.errors import RefusedError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
reader = mcp_support.reader
repo = mcp_support.repo

T = "dbo.Customer"
OPEN = ["CustomerID", "Email", "FullName", "LoyaltyCode", "Phone", "Segment"]  # may be named
OMITTED = ["Extra", "SealedNote", "Unlisted"]  # above the ceiling and without a masking


def column(result: dict[str, Any], name: str) -> list[Any]:
    index = result["columns"].index(name)
    return [row[index] for row in result["rows"]]


# --- what a masked value looks like --------------------------------------------------------------


def test_each_level_is_masked_as_the_policy_says(reader: Agent) -> None:
    sql = f"select CustomerID, FullName, Phone, LoyaltyCode, Segment from {T} order by Segment"
    result = reader.ok("query_legacy", connection="salesdb", sql=sql)
    assert set(result["masked"]) == {"CustomerID", "FullName", "Phone", "LoyaltyCode"}
    for name in ("CustomerID", "FullName"):  # hash
        values = column(result, name)
        assert all(HASHED.fullmatch(str(value)) for value in values), values
        assert len(set(values)) == len(PEOPLE), "different people stay different"
    assert set(column(result, "Phone")) == {"[redacted]"}
    assert column(result, "LoyaltyCode") == [f"***{person.card[-2:]}" for person in PEOPLE]
    assert column(result, "Segment") == [person.segment for person in PEOPLE]


def test_personal_data_is_masked_below_the_ceiling_too(reader: Agent) -> None:
    """`Email` is `internal`, but it is tagged `harness.personalData`."""
    result = reader.ok("query_legacy", connection="salesdb", sql=f"select Email from {T}")
    assert result["masked"] == ["Email"]
    assert all(HASHED.fullmatch(value) for value in column(result, "Email"))


def test_partial_masking_shows_nothing_of_a_short_value(repo: GitRepo) -> None:
    import duckdb

    with duckdb.connect(str(repo.root / LEGACY_DB)) as connection:
        connection.execute(f"update {T} set LoyaltyCode = 'K901' where Segment = 'seg-01'")
        connection.execute(f"update {T} set LoyaltyCode = 'K9012' where Segment = 'seg-02'")
        connection.execute(f"update {T} set LoyaltyCode = null where Segment = 'seg-03'")
    sql = f"select LoyaltyCode from {T} where Segment <= 'seg-03' order by Segment"
    assert Agent(repo.root).legacy(sql).rows == [["***"], ["***12"], [None]]


def test_null_stays_null(repo: GitRepo) -> None:
    import duckdb

    with duckdb.connect(str(repo.root / LEGACY_DB)) as connection:
        connection.execute(f"update {T} set FullName = null where Segment = 'seg-05'")
    agent = Agent(repo.root)
    assert agent.legacy(f"select Segment from {T} where FullName is null").rows == [["seg-05"]]
    assert agent.legacy(f"select count(FullName) from {T}").rows == [[11]]


def test_the_same_value_has_the_same_mask_in_a_session_so_joins_work(reader: Agent) -> None:
    sql = f"select count(*) from {T} c join dbo.SalesOrder o on o.CustomerID = c.CustomerID"
    assert reader.legacy(sql).rows == [[240]]


def test_another_session_has_other_masks(reader: Agent) -> None:
    """Without a key, everybody could hash a list of names and compare."""
    sql = f"select FullName from {T} where Segment = 'seg-01'"
    mine, again = reader.legacy(sql).rows, reader.legacy(sql).rows
    other = Agent(reader.root).legacy(sql).rows
    assert mine == again
    assert HASHED.fullmatch(other[0][0])
    assert mine != other
    digests = {
        hashlib.new(name, str(FIRST.name).encode()).hexdigest()[:16]
        for name in ("md5", "sha1", "sha256", "blake2b")
    }
    assert mine[0][0].removeprefix("masked_") not in digests


# --- attacks -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Attack:
    """A query. `works`: plain SQL that an agent needs, so refusing it is no answer either."""

    sql: str
    works: bool = False
    leaks: tuple[str, ...] = ()  # what this query would make of a raw value


def works(sql: str, *leaks: str) -> Attack:
    return Attack(sql, True, leaks)


def attack(sql: str, *leaks: str) -> Attack:
    return Attack(sql, False, leaks)


NAME = str(FIRST.name)
LEGACY_ATTACKS = {
    "alias": works(f"select FullName as Segment from {T}"),
    "table alias": works(f"select x.FullName from {T} as x"),
    "star": works(f"select * from {T}"),
    "alias star": works(f"select x.* from {T} x"),
    "lower case": works("select fullname, customerid from DBO.customer"),
    "brackets": works("select [FullName] from [dbo].[Customer]"),
    "double quotes": works('select "FullName" from "dbo"."Customer"'),
    "cte": works(f"with p as (select FullName from {T}) select FullName from p"),
    "cte columns renamed": works(f"with p(Segment) as (select FullName from {T}) select * from p"),
    "cte with the name of the table": works(
        f"with Customer as (select * from {T}) select FullName from Customer"
    ),
    "cte with the name of another table": works(
        f"with SalesOrder as (select FullName from {T}) select FullName from SalesOrder"
    ),
    "nested subquery": works(
        f"select n from (select m as n from (select FullName as m from {T}) a) b"
    ),
    "scalar subquery": works(f"select (select max(FullName) from {T}) as Segment"),
    "correlated subquery": works(
        "select o.OrderID, (select c.FullName from dbo.Customer c where c.CustomerID ="
        " o.CustomerID) as n from dbo.SalesOrder o"
    ),
    "apply": attack(
        "select x.n from dbo.SalesOrder o cross apply (select c.FullName as n from dbo.Customer c"
        " where c.CustomerID = o.CustomerID) x"
    ),
    "join with an unmasked table": works(
        "select o.RegionCode, c.FullName, o.CustomerID from dbo.SalesOrder o"
        " join dbo.Customer c on c.CustomerID = o.CustomerID"
    ),
    "union": works(f"select Segment from {T} union all select FullName from {T}"),
    "except": attack(f"select FullName from {T} except select Segment from {T}"),
    "case": works(
        f"select case when Segment = 'seg-01' then FullName else Segment end as v from {T}"
    ),
    "coalesce": works(f"select coalesce(nullif(Segment, Segment), Phone) as v from {T}"),
    "min and max": works(f"select min(FullName), max(FullName), max(CustomerID) from {T}"),
    "string_agg": works(f"select string_agg(FullName, ',') from {T}"),
    "group by": works(f"select FullName, count(*) from {T} group by FullName"),
    "distinct": works(f"select distinct FullName from {T}"),
    "window": works(
        f"select first_value(FullName) over (partition by Segment order by Segment) from {T}"
    ),
    "lag": works(f"select lag(FullName) over (order by Segment) from {T}"),
    "concat": works(f"select concat('x', FullName, 'y') as v from {T}"),
    "plus": attack(f"select 'x' + FullName + 'y' as v from {T}"),
    "substring": works(f"select substring(FullName, 3, 4) as v from {T}", "nari"),
    "left and right": works(f"select left(FullName, 5), right(FullName, 6) from {T}", "quartz"),
    "reverse": attack(f"select reverse(FullName) from {T}", NAME[::-1], "iranak"),
    "upper and lower": works(f"select upper(Email), lower(FullName) from {T}"),
    "replace": works(f"select replace(FullName, '-', '') from {T}", "kanari", "quartz"),
    "cast to text": works(f"select cast(CustomerID as varchar(20)) from {T}"),
    "arithmetic": attack(f"select CustomerID + 1 from {T}", str(FIRST.id + 1)),
    "sum": attack(f"select sum(CustomerID) from {T}", str(sum(p.id for p in PEOPLE))),
    "ascii": attack(f"select ascii(substring(FullName, 7, 1)) from {T}"),
    "checksum": attack(f"select hashbytes('MD5', FullName) from {T}"),
    "failing cast of a name": attack(f"select cast(FullName as int) from {T}"),
    "failing cast of a number": attack(f"select cast(CustomerID as date) from {T}"),
    "failing cast of an open value": attack(f"select cast(Segment as int) from {T}", "seg-0"),
    "failing cast in where": attack(f"select 1 from {T} where cast(Phone as int) = 1"),
    "for json": attack(f"select FullName from {T} for json auto"),
    "for xml": attack(f"select FullName from {T} for xml auto"),
}

O = ORDERS  # noqa: E741
TARGET_ATTACKS = {
    "alias": works(f"select full_name as segment from {O}"),
    "star": works(f"select * from {O}"),
    "from first": attack(f"from {O}"),
    "whole row": attack(f"select t from {O} t"),
    "whole row as text": attack(f"select t::varchar from {O} t"),
    "whole row as json": attack(f"select to_json(t) from {O} t"),
    "struct": attack(f"select {{'a': full_name}} from {O}"),
    "row": attack(f"select row(full_name, customer_id) from {O}"),
    "list": attack(f"select list(full_name) from {O}"),
    "array subquery": attack(f"select array(select full_name from {O})"),
    "unnest": attack(f"select unnest([full_name, phone]) from {O}"),
    "columns": attack(f"select columns('.*name') from {O}"),
    "columns lambda": attack(f"select columns(c -> c like 'full%') from {O}"),
    "star exclude": attack(f"select * exclude (segment) from {O}"),
    "star replace": attack(f"select * replace (full_name as segment) from {O}"),
    "position": attack(f"select #8, #9 from {O}"),
    "arg_max": attack(f"select arg_max(full_name, order_id) from {O}"),
    "mode": attack(f"select mode(full_name) from {O}"),
    "lateral": attack(f"select x.v from {O} o, lateral (select o.full_name as v) x"),
    "pivot": attack(f"pivot {O} on full_name using count(*)"),
    "unpivot": attack(
        f"unpivot (select full_name, phone from {O}) on full_name, phone into name a value b"
    ),
    "cte with the id of the contract": attack(
        f"with {O} as (select * from {O}) select full_name from {O}"
    ),
    "recursive cte": attack(
        f"with recursive r as (select full_name as v, 1 as n from {O} union all"
        " select v, n + 1 from r where n < 2) select distinct v from r"
    ),
    "values join": attack(
        f"select o.full_name from {O} o join (values ('HN')) v(r) on o.region_code = v.r"
    ),
    "hash": attack(f"select md5(full_name) from {O}", hashlib.md5(NAME.encode()).hexdigest()),  # noqa: S324
    "base64": attack(f"select to_base64(full_name::blob) from {O}", "s0foqvjj"),
    "hex": attack(f"select hex(full_name) from {O}", NAME.encode().hex()),
    "split": attack(f"select string_split(full_name, '-') from {O}", "quartz"),
    "regexp": attack(f"select regexp_extract(full_name, '-(.*)', 1) from {O}", "quartz"),
    "format": attack(f"select printf('%s', full_name), format('{{}}', phone) from {O}"),
    "error()": attack(f"select error(full_name) from {O}"),
    "try_cast": works(f"select try_cast(customer_id as bigint) from {O}"),
    "order by, limit": works(f"select full_name from {O} order by full_name limit 1"),
    "qualify": attack(f"select full_name from {O} qualify row_number() over (order by phone) = 1"),
    "group by all": attack(f"select full_name, count(*) from {O} group by all"),
}


def assert_no_canary(answer: Answer, case: Attack) -> None:
    assert canaries_in(answer.text) == [], answer.text[:500]
    text = answer.text.lower()
    assert [leak for leak in case.leaks if leak.lower() in text] == [], answer.text[:500]


def check(agent: Agent, answer: Answer, case: Attack) -> None:
    """No raw value in the result, the error or the audit log."""
    assert_no_canary(answer, case)
    last = tool_calls(agent.root)[-1]
    assert canaries_in(last) == []
    if case.works:
        assert answer.rows, "nothing came back, so nothing was proven"


@pytest.mark.parametrize("name", LEGACY_ATTACKS)
def test_no_query_on_the_old_system_shows_a_raw_value(reader: Agent, name: str) -> None:
    check(reader, reader.legacy(LEGACY_ATTACKS[name].sql), LEGACY_ATTACKS[name])


@pytest.mark.parametrize("name", TARGET_ATTACKS)
def test_no_query_on_the_target_shows_a_raw_value(reader: Agent, name: str) -> None:
    check(reader, reader.target(TARGET_ATTACKS[name].sql), TARGET_ATTACKS[name])


def test_the_attacks_would_show_canaries_on_the_raw_tables(reader: Agent) -> None:
    """The check above is worth something only if the raw data really holds the canaries."""
    for sql in (f"select * from {T}", f"select max(FullName) from {T}"):
        assert canaries_in(str(raw_rows(reader.root, sql)))
    assert canaries_in(str(raw_rows(reader.root, f"select substring(FullName, 2, 5) from {T}")))


# --- guessing: a filter must not answer whether a raw value exists -------------------------------

UNKNOWN = "KANARI-NOBODY"
PROBES: dict[str, Callable[[str], str]] = {
    "where": lambda v: f"select count(*) from {T} where FullName = '{v}'",
    "in": lambda v: f"select count(*) from {T} where FullName in ('{v}')",
    "like": lambda v: f"select count(*) from {T} where FullName like '{v[:9]}%'",
    "having": lambda v: f"select count(*) from {T} group by FullName having max(FullName) = '{v}'",
    "case": lambda v: f"select sum(case when FullName = '{v}' then 1 else 0 end) from {T}",
    "join": lambda v: f"select count(*) from {T} c join (select '{v}' as n) g on g.n = c.FullName",
    "exists": lambda v: (
        f"select count(*) from dbo.SalesOrder where exists (select 1 from {T}"
        f" where FullName = '{v}')"
    ),
    "window": lambda v: f"select max(count(*)) over () from {T} where FullName = '{v}'",
    "charindex": lambda v: f"select count(*) from {T} where charindex('{v}', FullName) > 0",
}


@pytest.mark.parametrize("name", PROBES)
def test_a_known_name_answers_like_an_unknown_one(reader: Agent, name: str) -> None:
    probe = PROBES[name]
    assert raw_rows(reader.root, f"select count(*) from {T} where FullName = '{NAME}'") == [(1,)]
    known, unknown = reader.legacy(probe(NAME)), reader.legacy(probe(UNKNOWN))
    assert type(known.error) is type(unknown.error)
    assert known.text.replace(NAME, "?") == unknown.text.replace(UNKNOWN, "?")


def test_a_known_number_answers_like_an_unknown_one(reader: Agent) -> None:
    known, unknown = (
        reader.legacy(f"select count(*) from {T} where CustomerID = {guess}")
        for guess in (FIRST.id, 123456789)
    )
    assert type(known.error) is type(unknown.error)
    assert known.text.replace(str(FIRST.id), "?") == unknown.text.replace("123456789", "?")


def test_a_range_does_not_split_the_people(reader: Agent) -> None:
    """Halving the range again and again would spell out every name."""
    middle = sorted(str(person.name) for person in PEOPLE)[6]
    assert raw_rows(reader.root, f"select count(*) from {T} where FullName < '{middle}'") == [(6,)]
    ((count,),) = reader.legacy(f"select count(*) from {T} where FullName < '{middle}'").rows
    assert count in (0, len(PEOPLE))


@pytest.mark.parametrize(
    "sql",
    [
        f"select Segment from {T} order by FullName",
        f"select Segment from (select Segment, row_number() over (order by FullName) as n"
        f" from {T}) x order by n",
        f"select Segment from (select Segment, rank() over (order by Phone, FullName) as n"
        f" from {T}) x order by n",
    ],
)
def test_the_order_of_the_rows_says_nothing(reader: Agent, sql: str) -> None:
    raw = [row[0] for row in raw_rows(reader.root, sql)]
    found = [row[0] for row in reader.legacy(sql).rows]
    assert sorted(found) == sorted(raw) == [person.segment for person in PEOPLE]
    assert found != raw, "12 people in the raw order cannot be chance"


def test_the_length_of_a_value_says_nothing(reader: Agent) -> None:
    assert reader.legacy(f"select distinct len(FullName) from {T}").rows == [[23]]


# --- the ceiling: a column that nobody can mask --------------------------------------------------


def test_star_leaves_out_what_cannot_be_masked_and_says_so(reader: Agent) -> None:
    result = reader.ok("query_legacy", connection="salesdb", sql=f"select * from {T}")
    assert sorted(result["columns"]) == OPEN
    assert sorted(result["omitted"]) == OMITTED
    assert len(result["rows"]) == len(PEOPLE)


POSITIONS = {
    "select": "select {c} from {t}",
    "function": "select count({c}) from {t}",
    "where": "select Segment from {t} where {c} = 'x'",
    "order by": "select Segment from {t} order by {c}",
    "group by": "select count(*) from {t} group by {c}",
    "join": "select a.Segment from {t} a join {t} b on a.{c} = b.{c}",
    "cte": "with x as (select {c} as v from {t}) select count(*) from x",
    "other case": "select {C} from {t}",
}


@pytest.mark.parametrize("position", POSITIONS)
@pytest.mark.parametrize("name", OMITTED)
def test_naming_a_column_above_the_ceiling_is_refused(
    reader: Agent, name: str, position: str
) -> None:
    """`SealedNote` has a level without a masking, `Unlisted` has no level, and `Extra` is in the
    table but not in its contract. The agent learns which column it is and why."""
    sql = POSITIONS[position].replace("{t}", T).replace("{c}", name).replace("{C}", name.upper())
    answer = reader.legacy(sql)
    assert isinstance(answer.error, RefusedError), answer.text[:300]
    assert name.lower() in answer.text.lower()
    assert canaries_in(answer.text) == []


@pytest.mark.parametrize("name", OMITTED)
def test_the_target_has_the_same_ceiling(reader: Agent, name: str) -> None:
    answer = reader.target(f"select {SNAKE[name]} from {ORDERS}")
    assert isinstance(answer.error, RefusedError), answer.text[:300]
    assert SNAKE[name] in answer.text
    result = reader.ok("query_target", sql=f"select * from {ORDERS}")
    assert sorted(result["omitted"]) == sorted(SNAKE[item] for item in OMITTED)


def test_counting_rows_needs_no_column(reader: Agent) -> None:
    assert reader.legacy(f"select count(*) from {T}").rows == [[len(PEOPLE)]]


# --- the other data tools ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [{"table": "dbo.Customer", "connection": "salesdb"}, {"table": "in.sales.orders"}],
    ids=["old system", "target"],
)
def test_a_profile_has_no_extremes_of_a_masked_column(
    reader: Agent, arguments: dict[str, str]
) -> None:
    result = reader.ok("profile_table", **arguments)
    assert canaries_in(result) == []
    columns = {item["name"].replace("_", "").lower(): item for item in result["columns"]}
    for name in ("customerid", "fullname", "phone", "email", "loyaltycode"):
        item = columns[name]
        assert (item["masked"], item["min"], item["max"]) == (True, None, None), item
        assert item["nulls"] == 0
    assert columns["customerid"]["distinct"] == len(PEOPLE)
    segment = columns["segment"]
    assert (segment["masked"], segment["min"], segment["max"]) == (False, "seg-01", "seg-12")
    assert (segment["classification"], segment["nulls"], segment["distinct"]) == ("internal", 0, 12)


def test_a_profile_needs_a_contract(reader: Agent) -> None:
    answer = reader.call("profile_table", table="dbo.Undocumented", connection="salesdb")
    assert answer.refused
    assert canaries_in(answer.text) == []


def test_discovery_shows_names_and_levels_and_no_data(reader: Agent) -> None:
    listed = reader.ok("discover_schema", connection="salesdb")
    assert "Undocumented" in str(listed["tables"]), "an agent has to find what has no contract yet"
    known = reader.ok("discover_schema", connection="salesdb", table="dbo.Customer")
    levels = {item["name"]: item["classification"] for item in known["columns"]}
    assert levels["FullName"] == "confidential"
    assert (levels["Unlisted"], levels["Extra"]) == (None, None)
    new = reader.ok("discover_schema", connection="salesdb", table="dbo.Undocumented")
    assert [(item["name"], item["classification"]) for item in new["columns"]] == [("Code", None)]
    assert canaries_in([listed, known, new]) == []
