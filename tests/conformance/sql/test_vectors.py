"""Every catalog vector runs on the reference engine (SPEC 7.3, D-024).

Solved when (canonical-sql): `uv run pytest tests/conformance/sql` is green: vectors executed on
the reference engine. Each vector is written as canonical SQL by `vector_sql`, rendered for DuckDB
with the overrides of `platforms/duckdb/functions.yaml`, executed, and compared by type and value.
The D-038 and D-047 semantics are also checked with vectors written here, so a catalog whose own
vectors agree with a wrong implementation still fails.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import duckdb  # the reference engine: missing, the suite fails instead of skipping
import pytest
from sql_catalog import (
    REFERENCE,
    dialect,
    functions,
    mismatch,
    overrides,
    typemap,
    vector_ids,
)

from harness.core.artifacts.platform import Vector
from harness.core.sql import render_sql, vector_sql

ZONE = "Asia/Ho_Chi_Minh"


def execute(sql: str) -> list[Any]:
    """Run SQL on a fresh in-memory DuckDB and return the `result` column, row by row."""
    connection = duckdb.connect(":memory:")
    try:
        connection.execute("set TimeZone = 'UTC'")
        cursor = connection.execute(sql)
        columns = [column[0].lower() for column in cursor.description]
        assert "result" in columns, f"no `result` column in {columns}: {sql}"
        index = columns.index("result")
        return [row[index] for row in cursor.fetchall()]
    finally:
        connection.close()


def run(name: str, vector: Vector) -> tuple[str, list[Any]]:
    function = functions()[name]
    sql = render_sql(
        vector_sql(function, vector),
        dialect(REFERENCE),
        overrides=overrides(REFERENCE),
        typemap=typemap(REFERENCE),
    )
    return sql, execute(sql)


@pytest.mark.parametrize(("name", "index"), vector_ids())
def test_vector_passes_on_the_reference_engine(name: str, index: int) -> None:
    function = functions()[name]
    vector = function.vectors[index]
    sql, results = run(name, vector)
    if getattr(function, "kind", "scalar") == "window":
        assert isinstance(vector.out, list)
        assert len(results) == len(vector.out), sql
        problems = [mismatch(got, want) for got, want in zip(results, vector.out, strict=True)]
        assert [p for p in problems if p] == [], f"{name}.vectors[{index}]: {sql}"
    else:
        assert len(results) == 1, f"one row expected: {sql}"
        problem = mismatch(results[0], vector.out)
        assert problem is None, f"{name}.vectors[{index}]: {problem}\n{sql}"


def test_the_suite_has_vectors_to_run() -> None:
    assert vector_ids(), "no vector found in platforms/_canonical/functions.yaml"


def loosely_equal(actual: Any, expected: Any) -> bool:
    """Compare values whose return type the catalog chooses: numbers by value, dates by day."""
    if expected is None or actual is None:
        return actual is None and expected is None
    if isinstance(expected, int | float | Decimal) and not isinstance(expected, bool):
        numeric = isinstance(actual, int | float | Decimal) and not isinstance(actual, bool)
        return numeric and Decimal(str(actual)) == Decimal(str(expected))
    if type(expected) is dt.date:
        if type(actual) is dt.datetime:
            return (
                actual.tzinfo is None and actual.time() == dt.time() and actual.date() == expected
            )
        return type(actual) is dt.date and actual == expected
    if isinstance(expected, dt.datetime):
        return type(actual) is dt.datetime and actual.tzinfo is None and actual == expected
    return bool(type(actual) is type(expected) and actual == expected)


D = dt.date
T = dt.datetime
SEMANTICS: list[tuple[str, list[Any], Any]] = [
    # D-038: round is half away from zero, also for negatives and binary-unfriendly decimals.
    ("round", [{"number": "2.5"}, 0], Decimal("3")),
    ("round", [{"number": "-2.5"}, 0], Decimal("-3")),
    ("round", [{"number": "1.005"}, 2], Decimal("1.01")),
    ("round", [{"number": "-1.005"}, 2], Decimal("-1.01")),
    ("round", [{"number": "1234.5"}, 0], Decimal("1235")),
    ("round", [None, 0], None),
    ("round_half_even", [{"number": "2.5"}, 0], Decimal("2")),
    ("round_half_even", [{"number": "3.5"}, 0], Decimal("4")),
    ("round_half_even", [{"number": "-2.5"}, 0], Decimal("-2")),
    # D-038: ISO weeks start on Monday. 2026-01-04 is a Sunday.
    ("date_trunc", ["week", {"date": "2026-01-04"}], D(2025, 12, 29)),
    ("date_trunc", ["week", {"date": "2025-12-29"}], D(2025, 12, 29)),
    ("date_trunc", ["month", {"date": "2026-02-28"}], D(2026, 2, 1)),
    ("date_trunc_week", [{"date": "2026-01-04"}, "sunday"], D(2026, 1, 4)),
    ("date_trunc_week", [{"date": "2026-01-03"}, "sunday"], D(2025, 12, 28)),
    ("week_of_year", [{"date": "2026-01-01"}], 1),
    ("week_of_year", [{"date": "2027-01-01"}], 53),
    ("week_of_year", [{"date": "2021-01-01"}], 53),
    ("week_of_year", [{"date": "2025-12-29"}], 1),
    # D-038 and D-047: UTC storage, local business time through IANA zones, with summer time.
    ("to_local", [{"timestamp": "2026-01-31T18:30:00Z"}, ZONE], T(2026, 2, 1, 1, 30)),
    ("to_local", [{"timestamp": "2026-07-01T12:00:00Z"}, "Europe/Berlin"], T(2026, 7, 1, 14)),
    ("to_local", [{"timestamp": "2026-01-15T12:00:00Z"}, "Europe/Berlin"], T(2026, 1, 15, 13)),
    ("to_local", [None, ZONE], None),
    ("to_utc", [{"timestamp": "2026-02-01T01:30:00"}, ZONE], T(2026, 1, 31, 18, 30)),
    ("to_utc", [{"timestamp": "2026-07-01T14:00:00"}, "Europe/Berlin"], T(2026, 7, 1, 12)),
    ("to_utc", [None, ZONE], None),
    # Exact elapsed time: the time of day stays, and a day is 24 hours.
    (
        "timestamp_add",
        ["day", -7, {"timestamp": "2026-03-05T10:20:30"}],
        T(2026, 2, 26, 10, 20, 30),
    ),
    ("timestamp_add", ["day", 1, {"timestamp": "2028-02-28T23:59:59"}], T(2028, 2, 29, 23, 59, 59)),
    ("timestamp_add", ["hour", 25, {"timestamp": "2025-12-31T00:30:00Z"}], T(2026, 1, 1, 1, 30)),
    ("timestamp_add", ["minute", -1, {"timestamp": "2026-03-01T00:00:00"}], T(2026, 2, 28, 23, 59)),
    (
        "timestamp_add",
        ["second", 90, {"timestamp": "2026-06-30T23:59:00"}],
        T(2026, 7, 1, 0, 0, 30),
    ),
    ("timestamp_add", ["day", 0, {"timestamp": "2026-03-05T10:20:30"}], T(2026, 3, 5, 10, 20, 30)),
    ("timestamp_add", ["day", 1, None], None),
    ("timestamp_add", ["hour", None, {"timestamp": "2026-03-05T10:20:30"}], None),
    ("format_year_month", [{"date": "2026-02-28"}], "2026-02"),
    ("format_year_month", [{"timestamp": "2026-12-31T23:59:59"}], "2026-12"),
    ("format_year_month", [None], None),
    ("safe_divide", [1, 0], None),
    ("safe_divide", [3, 2], Decimal("1.5")),
    ("safe_divide", [None, 2], None),
    ("coalesce", [None, 2], 2),
    ("nullif", [1, 1], None),
]


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    SEMANTICS,
    ids=[f"{name}{tuple(args)}" for name, args, _ in SEMANTICS],
)
def test_semantics_of_d038_and_d047_on_the_reference_engine(
    name: str, args: list[Any], expected: Any
) -> None:
    vector = Vector.model_validate({"in": args, "out": None})
    sql, results = run(name, vector)
    assert len(results) == 1, sql
    assert loosely_equal(results[0], expected), f"got {results[0]!r}, expected {expected!r}\n{sql}"


def test_report_month_is_taken_in_the_business_timezone() -> None:
    # RET-001: an order at 18:30 UTC on 31 January belongs to February in Ho Chi Minh City.
    canonical = (
        "select format_year_month(to_local(cast('2026-01-31 18:30:00' as timestamp),"
        " :business_timezone)) as result"
    )
    sql = render_sql(
        canonical, dialect(REFERENCE), business_timezone=ZONE, overrides=overrides(REFERENCE)
    )
    assert execute(sql) == ["2026-02"]


def on_the_reference_engine(canonical: str, **parameters: tuple[str, Any]) -> list[Any]:
    """Run one canonical query with parameters."""
    return execute(
        render_sql(
            canonical, dialect(REFERENCE), overrides=overrides(REFERENCE), parameters=parameters
        )
    )


def test_timestamp_add_takes_the_count_from_a_column_and_from_a_parameter() -> None:
    rows = (
        "(select 1 as n, cast('2026-03-01 00:00:00' as timestamp) as at"
        " union all select -36 as n, cast('2026-03-01 00:00:00' as timestamp) as at"
        " union all select null as n, cast('2026-03-01 00:00:00' as timestamp) as at) as t"
    )
    found = on_the_reference_engine(
        f"select timestamp_add('hour', n, at) as result from {rows} order by n nulls last"  # noqa: S608
    )
    assert found == [T(2026, 2, 27, 12), T(2026, 3, 1, 1), None]
    found = on_the_reference_engine(
        f"select timestamp_add('day', -:lookback_days, at) as result from {rows}",  # noqa: S608
        lookback_days=("integer", 7),
    )
    assert found == [T(2026, 2, 22)] * 3


@pytest.mark.parametrize(
    ("touched", "inside"),
    [
        ("2026-06-08 09:00:00", True),  # exactly 7 days
        ("2026-06-08 08:59:59", False),  # a second more
        ("2026-06-08 23:59:59", True),
        ("2026-06-15 09:00:00", True),
    ],
)
def test_a_lookback_counts_elapsed_time_and_not_dates(touched: str, inside: bool) -> None:
    """`date_add` would compare dates, and let a touch of 7 days and 9 hours in."""
    found = on_the_reference_engine(
        f"select cast('{touched}' as timestamp) >= timestamp_add('day', -:lookback_days,"
        " cast('2026-06-15 09:00:00' as timestamp)) as result",
        lookback_days=("integer", 7),
    )
    assert found == [inside]
