"""ODCS quality rules run on a real relation (V7): library metrics, operators and SQL rules.

Every expectation about the meaning of an ODCS quality rule is in this file. The semantics follow
ODCS 3.2.0 as recorded in `docs/REFERENCES.md`. Where ODCS is silent, the harness follows the
proposed defaults of Q-056 (SQL placeholders), Q-057 (Between bounds) and Q-058 (how the metrics
count, percent, nulls); each of those has a test of its own below, named after its question, so
that an owner decision changes one test.

The table has six rows, chosen so that every count is different:

| id | region | status | amount | code  | tag  |
|----|--------|--------|--------|-------|------|
| 1  | HN     | F      | 10.00  | a     | null |
| 2  | HN     | F      | 20.00  | b     | null |
| 3  | HCM    | P      | 0.00   | b     | x    |
| 4  | DN     | C      | -5.00  | null  | y    |
| 5  | DN     | C      | null   | ''    | z    |
| 6  | null   | F      | 7.00   | N/A   | w    |
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import duckdb
import pytest

from harness.core.verify.quality import QualityResult, check_rule
from harness.errors import ConfigError

type Query = Callable[[str], list[tuple[Any, ...]]]

TABLE = '"s"."t"'
ROWS = 6


@pytest.fixture
def query() -> Iterator[Query]:
    connection = duckdb.connect()
    connection.execute(
        "create schema s;"
        " create table s.t (id integer, region varchar, status varchar, amount decimal(18, 2),"
        " code varchar, tag varchar);"
        " insert into s.t values"
        " (1, 'HN', 'F', 10.00, 'a', null),"
        " (2, 'HN', 'F', 20.00, 'b', null),"
        " (3, 'HCM', 'P', 0.00, 'b', 'x'),"
        " (4, 'DN', 'C', -5.00, null, 'y'),"
        " (5, 'DN', 'C', null, '', 'z'),"
        " (6, null, 'F', 7.00, 'N/A', 'w');"
    )
    try:
        yield lambda sql: connection.execute(sql).fetchall()
    finally:
        connection.close()


@pytest.fixture
def empty() -> Iterator[Query]:
    connection = duckdb.connect()
    connection.execute("create schema s; create table s.t (id integer, amount decimal(18, 2))")
    try:
        yield lambda sql: connection.execute(sql).fetchall()
    finally:
        connection.close()


def check(query: Query, rule: dict[str, Any], column: str | None = None) -> QualityResult:
    return check_rule(query, rule, TABLE, column)


def library(metric: str, **rest: Any) -> dict[str, Any]:
    return {"id": f"probe_{metric}", "type": "library", "metric": metric, **rest}


def number(result: QualityResult) -> float:
    assert result.value is not None, result.detail
    return float(result.value)


# --- rowCount and the operators -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("operator", "bound", "passed"),
    [
        ("mustBe", ROWS, True),
        ("mustBe", ROWS - 1, False),
        ("mustNotBe", ROWS, False),
        ("mustNotBe", 0, True),
        ("mustBeGreaterThan", ROWS - 1, True),
        ("mustBeGreaterThan", ROWS, False),
        ("mustBeGreaterOrEqualTo", ROWS, True),
        ("mustBeGreaterOrEqualTo", ROWS + 1, False),
        ("mustBeLessThan", ROWS + 1, True),
        ("mustBeLessThan", ROWS, False),
        ("mustBeLessOrEqualTo", ROWS, True),
        ("mustBeLessOrEqualTo", ROWS - 1, False),
        ("mustBeBetween", [1, 10], True),
        ("mustBeBetween", [7, 10], False),
        ("mustBeBetween", [0, 2], False),
        ("mustNotBeBetween", [7, 10], True),
        ("mustNotBeBetween", [1, 10], False),
    ],
)
def test_row_count_with_each_operator(
    query: Query, operator: str, bound: Any, passed: bool
) -> None:
    result = check(query, library("rowCount", **{operator: bound}))
    assert number(result) == ROWS
    assert result.passed is passed, result.detail


def test_a_failed_rule_says_why(query: Query) -> None:
    result = check(query, library("rowCount", mustBeGreaterThan=100))
    assert not result.passed
    assert result.detail


def test_a_rule_with_a_metric_and_no_type_is_a_library_rule(query: Query) -> None:
    result = check(query, {"id": "probe", "metric": "rowCount", "mustBe": ROWS})
    assert result.passed, result.detail
    assert number(result) == ROWS


# --- property-level metrics ---------------------------------------------------------------------


def test_null_values_counts_the_nulls_of_the_column(query: Query) -> None:
    result = check(query, library("nullValues", mustBe=0), "amount")
    assert number(result) == 1
    assert not result.passed
    assert check(query, library("nullValues", mustBeLessOrEqualTo=1), "amount").passed


def test_invalid_values_counts_values_outside_the_valid_list(query: Query) -> None:
    rule = library("invalidValues", arguments={"validValues": ["F", "P"]}, mustBe=0)
    result = check(query, rule, "status")
    assert number(result) == 2  # the two C
    assert not result.passed


def test_invalid_values_passes_when_every_value_is_valid(query: Query) -> None:
    rule = library("invalidValues", arguments={"validValues": ["F", "P", "C"]}, mustBe=0)
    result = check(query, rule, "status")
    assert number(result) == 0
    assert result.passed, result.detail


def test_invalid_values_with_a_pattern(query: Query) -> None:
    narrow = library("invalidValues", arguments={"pattern": "^[FP]$"}, mustBe=0)
    assert number(check(query, narrow, "status")) == 2  # the two C
    wide = library("invalidValues", arguments={"pattern": "^[A-Z]$"}, mustBe=0)
    assert check(query, wide, "status").passed


def test_duplicate_values_of_a_unique_column_pass(query: Query) -> None:
    result = check(query, library("duplicateValues", mustBe=0), "id")
    assert number(result) == 0
    assert result.passed, result.detail


def test_duplicate_values_of_a_repeated_column_fail(query: Query) -> None:
    result = check(query, library("duplicateValues", mustBe=0), "status")
    assert number(result) > 0
    assert not result.passed


def test_object_level_duplicate_values_use_the_listed_properties(query: Query) -> None:
    unique = library("duplicateValues", arguments={"properties": ["id"]}, mustBe=0)
    assert check(query, unique).passed
    assert number(check(query, unique)) == 0
    repeated = library("duplicateValues", arguments={"properties": ["region", "status"]}, mustBe=0)
    result = check(query, repeated)
    assert number(result) > 0
    assert not result.passed
    # `status` repeats, but with `id` in the key every row is unique.
    wider = library("duplicateValues", arguments={"properties": ["id", "status"]}, mustBe=0)
    assert check(query, wider).passed


# --- SQL rules ----------------------------------------------------------------------------------


def test_a_sql_rule_runs_with_the_table_in_place_of_the_placeholder(query: Query) -> None:
    failing = {
        "id": "probe_sql",
        "type": "sql",
        "query": "select count(*) from ${table} where amount < 0",
        "mustBe": 0,
    }
    result = check(query, failing)
    assert number(result) == 1
    assert not result.passed
    holding = {**failing, "query": "select count(*) from ${table} where amount < -100"}
    assert check(query, holding).passed


def test_a_sql_rule_with_another_operator(query: Query) -> None:
    rule = {
        "id": "probe_sql",
        "type": "sql",
        "query": "select sum(amount) from ${table}",
        "mustBeGreaterThan": 30,
    }
    result = check(query, rule)
    assert number(result) == 32
    assert result.passed, result.detail


# --- Q-056: placeholders of SQL rules -----------------------------------------------------------


@pytest.mark.parametrize("table", ["${table}", "{table}", "{object}"])
def test_q056_object_placeholders(query: Query, table: str) -> None:
    sql = f"select count(*) from {table}"  # noqa: S608
    rule = {"id": "p", "type": "sql", "query": sql, "mustBe": ROWS}
    assert check(query, rule).passed


@pytest.mark.parametrize("column", ["${column}", "{column}", "{property}"])
def test_q056_property_placeholders_on_a_property_rule(query: Query, column: str) -> None:
    sql = f"select count(*) from ${{table}} where {column} < 0"  # noqa: S608
    result = check(query, {"id": "p", "type": "sql", "query": sql, "mustBe": 1}, "amount")
    assert number(result) == 1
    assert result.passed, result.detail


def test_q056_a_property_placeholder_on_an_object_rule_is_an_error(query: Query) -> None:
    sql = "select count(*) from ${table} where ${column} < 0"
    with pytest.raises(ConfigError):
        check(query, {"id": "p", "type": "sql", "query": sql, "mustBe": 0})


@pytest.mark.parametrize("token", ["${schema}", "{model}"])
def test_q056_an_unknown_placeholder_is_an_error(query: Query, token: str) -> None:
    sql = f"select count(*) from ${{table}} where id > {token}"  # noqa: S608
    with pytest.raises(ConfigError):
        check(query, {"id": "p", "type": "sql", "query": sql, "mustBe": 0})


# --- Q-057: bounds of the Between operators -----------------------------------------------------


def test_q057_must_be_between_excludes_its_bounds(query: Query) -> None:
    assert not check(query, library("rowCount", mustBeBetween=[ROWS, 10])).passed
    assert not check(query, library("rowCount", mustBeBetween=[1, ROWS])).passed
    assert check(query, library("rowCount", mustBeBetween=[ROWS - 1, ROWS + 1])).passed


def test_q057_must_not_be_between_is_its_negation(query: Query) -> None:
    assert check(query, library("rowCount", mustNotBeBetween=[ROWS, 10])).passed
    assert check(query, library("rowCount", mustNotBeBetween=[1, ROWS])).passed
    assert not check(query, library("rowCount", mustNotBeBetween=[ROWS - 1, ROWS + 1])).passed


# --- Q-058: how the library metrics count -------------------------------------------------------


def test_q058_percent_is_a_share_of_all_rows_on_a_0_to_100_scale(query: Query) -> None:
    rule = library("nullValues", unit="percent", mustBeLessThan=20)
    result = check(query, rule, "amount")
    assert number(result) == pytest.approx(100 / ROWS)
    assert result.passed, result.detail
    assert not check(query, {**rule, "mustBeLessThan": 10}, "amount").passed


def test_q058_rows_is_the_default_unit(query: Query) -> None:
    assert number(check(query, library("nullValues", unit="rows", mustBe=1), "amount")) == 1
    assert number(check(query, library("nullValues", mustBe=1), "amount")) == 1


def test_q058_percent_of_an_empty_table_is_zero(empty: Query) -> None:
    rule = library("nullValues", unit="percent", mustBe=0)
    result = check_rule(empty, rule, TABLE, "amount")
    assert number(result) == 0
    assert result.passed, result.detail


def test_q058_missing_values_counts_the_listed_values_and_nulls_only_when_listed(
    query: Query,
) -> None:
    without_null = library("missingValues", arguments={"missingValues": ["", "N/A"]}, mustBe=0)
    assert number(check(query, without_null, "code")) == 2
    with_null = library("missingValues", arguments={"missingValues": [None, "", "N/A"]}, mustBe=0)
    assert number(check(query, with_null, "code")) == 3


def test_q058_duplicate_values_count_every_row_of_a_repeated_value(query: Query) -> None:
    assert number(check(query, library("duplicateValues", mustBe=0), "status")) == 5
    assert number(check(query, library("duplicateValues", mustBe=0), "code")) == 2
    pair = library("duplicateValues", arguments={"properties": ["region", "status"]}, mustBe=0)
    assert number(check(query, pair)) == 4


def test_q058_nulls_are_not_duplicates(query: Query) -> None:
    result = check(query, library("duplicateValues", mustBe=0), "tag")
    assert number(result) == 0
    assert result.passed, result.detail


def test_q058_nulls_are_not_invalid(query: Query) -> None:
    rule = library("invalidValues", arguments={"validValues": ["HN", "HCM", "DN"]}, mustBe=0)
    result = check(query, rule, "region")
    assert number(result) == 0
    assert result.passed, result.detail


# --- review fixes (spec-guardian, 2026-12-22) ------------------------------------------------


def test_q058_object_level_duplicates_skip_a_null_in_any_key_part(query: Query) -> None:
    """Rows 1 and 2 share (tag, status) = (null, F); a null key part is no duplicate."""
    rule = library("duplicateValues", arguments={"properties": ["tag", "status"]}, mustBe=0)
    assert number(check(query, rule)) == 0
    assert check(query, rule).passed


def test_q058_a_null_in_the_second_key_part_is_skipped_too(query: Query) -> None:
    """(status, tag): the null is in the second part; the old rule only looked at the first."""
    rule = library("duplicateValues", arguments={"properties": ["status", "tag"]}, mustBe=0)
    assert number(check(query, rule)) == 0


def test_q056_braces_inside_a_string_literal_are_sql_not_placeholders(query: Query) -> None:
    rule = {
        "id": "probe_regex",
        "type": "sql",
        "query": "select count(*) from ${table} where not regexp_full_match(region, '^[A-Z]{2}$')",
        "mustBe": 1,
    }
    # HCM has three letters; the null region is not counted by `not regexp_full_match`.
    assert number(check(query, rule)) == 1


def test_q056_an_unknown_name_in_braces_outside_literals_is_still_an_error(query: Query) -> None:
    rule = {"id": "probe_typo", "type": "sql", "query": "select count(*) from {tabel}", "mustBe": 0}
    with pytest.raises(ConfigError, match="tabel"):
        check(query, rule)
