"""`harness.core.semantic.fixtures`: loading fixture inputs, comparing metric rows (SPEC 15.3)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from harness.core.artifacts.knowledge import FixtureTolerance, MetricFixture
from harness.core.semantic.fixtures import close, compare, load_inputs, rows_of
from harness.core.semantic.models import EntityColumn, SemanticEntity, SemanticJob
from harness.errors import ConfigError
from harness.interfaces import QueryResult

EXACT = FixtureTolerance()
DAY = "2026-02-01"
NEXT = "2026-02-02"


def rows(*pairs: tuple[str, Any]) -> list[dict[str, Any]]:
    return [{"order_date": day, "m": value} for day, value in pairs]


# --- compare --------------------------------------------------------------------------------------


def test_equal_rows_have_no_problem() -> None:
    assert compare(rows((DAY, 1), (NEXT, 2)), rows((NEXT, 2), (DAY, 1)), "m", EXACT) == []


def test_a_missing_row_names_its_key_and_the_expected_value() -> None:
    (problem,) = compare(rows((DAY, 1), (NEXT, 2)), rows((DAY, 1)), "m", EXACT)
    assert NEXT in problem
    assert "2" in problem
    assert "no row" in problem


def test_an_extra_row_names_its_key_and_the_value() -> None:
    (problem,) = compare(rows((DAY, 1)), rows((DAY, 1), (NEXT, 7)), "m", EXACT)
    assert NEXT in problem
    assert "7" in problem


def test_a_value_outside_the_tolerance_names_the_row_and_both_values() -> None:
    (problem,) = compare(rows((DAY, 150000)), rows((DAY, 165000)), "m", EXACT)
    assert DAY in problem
    assert "150000" in problem
    assert "165000" in problem


def test_an_empty_expectation_rejects_any_row() -> None:
    assert compare([], rows((DAY, 0)), "m", EXACT) != []
    assert compare([], [], "m", EXACT) == []


@pytest.mark.parametrize(
    ("tolerance", "expected", "actual", "equal"),
    [
        (FixtureTolerance(abs=0.5), 100, 100.5, True),
        (FixtureTolerance(abs=0.5), 100, 100.6, False),
        (FixtureTolerance(rel=0.01), 100, 101, True),
        (FixtureTolerance(rel=0.01), 100, 102, False),
        (FixtureTolerance(abs=1, rel=0.001), 1000, 1001, True),
        (EXACT, 277, 278, False),
    ],
)
def test_values_compare_within_the_absolute_or_relative_tolerance(
    tolerance: FixtureTolerance, expected: float, actual: float, equal: bool
) -> None:
    problems = compare(rows((DAY, expected)), rows((DAY, actual)), "m", tolerance)
    assert (problems == []) is equal, problems


def test_duplicate_keys_are_a_problem_on_either_side() -> None:
    doubled = rows((DAY, 1), (DAY, 1))
    assert any("two" in p and DAY in p for p in compare(doubled, rows((DAY, 1)), "m", EXACT))
    assert any("two" in p and DAY in p for p in compare(rows((DAY, 1)), doubled, "m", EXACT))


def test_every_column_but_the_metric_is_part_of_the_key() -> None:
    expected = [{"order_date": DAY, "region": "HN", "m": 1}]
    actual = [{"order_date": DAY, "region": "HCM", "m": 1}]
    problems = compare(expected, actual, "m", EXACT)
    assert len(problems) == 2, problems  # one missing, one unexpected


def test_a_row_without_the_metric_column_is_a_problem() -> None:
    assert compare(rows((DAY, 1)), [{"order_date": DAY}], "m", EXACT) != []


def test_null_equals_null_and_nothing_else() -> None:
    assert compare(rows((DAY, None)), rows((DAY, None)), "m", EXACT) == []
    assert compare(rows((DAY, None)), rows((DAY, 0)), "m", EXACT) != []
    assert compare(rows((DAY, 0)), rows((DAY, None)), "m", FixtureTolerance(abs=1)) != []


# --- close ----------------------------------------------------------------------------------------


def test_close_compares_numbers_of_any_type_by_value() -> None:
    assert close(Decimal("0.300000"), 0.3, EXACT)
    assert close(2, Decimal(2), EXACT)
    assert not close(Decimal("0.1"), 0.2, EXACT)


def test_close_compares_text_and_dates_exactly() -> None:
    assert close(dt.date(2026, 2, 1), DAY, EXACT)
    assert not close("HN", "HCM", FixtureTolerance(abs=10))


# --- rows_of --------------------------------------------------------------------------------------


def test_rows_of_gives_iso_dates_decimal_numbers_and_sorted_rows() -> None:
    result = QueryResult(
        columns=("order_date", "m"),
        rows=(
            (dt.date(2026, 2, 2), 2.5),
            (dt.date(2026, 2, 1), Decimal("1.50")),
            (dt.datetime(2026, 1, 31, 23, 0), 3),
        ),
    )
    found = rows_of(result)
    assert [row["order_date"] for row in found] == ["2026-01-31T23:00:00", DAY, NEXT]
    assert [row["m"] for row in found] == [Decimal(3), Decimal("1.50"), Decimal("2.5")]
    assert all(isinstance(row["m"], Decimal) for row in found)


def test_rows_of_keeps_null_and_text() -> None:
    result = QueryResult(columns=("region", "m"), rows=(("HN", None),))
    assert rows_of(result) == [{"region": "HN", "m": None}]


# --- load_inputs ----------------------------------------------------------------------------------

ORDERS = SemanticEntity(
    name="orders",
    relation="orders",
    columns=(
        EntityColumn(name="order_id", logical_type="integer", physical_type="BIGINT"),
        EntityColumn(name="order_date", logical_type="date", physical_type="DATE"),
        EntityColumn(name="amount", logical_type="number", physical_type="DECIMAL(38,6)"),
        EntityColumn(name="status", logical_type="string", physical_type="VARCHAR"),
    ),
)
JOB = SemanticJob(platform="duckdb", dialect="duckdb", metric="m", metrics=(), entities=(ORDERS,))


def a_fixture(inputs: dict[str, list[dict[str, Any]]]) -> MetricFixture:
    return MetricFixture.model_validate(
        {"description": "synthetic", "inputs": inputs, "expected": [], "tolerance": {"abs": 0}}
    )


def read(database: Path, sql: str) -> list[tuple[Any, ...]]:
    with duckdb.connect(str(database), read_only=True) as connection:
        return connection.execute(sql).fetchall()


def test_inputs_become_one_typed_table_per_entity(tmp_path: Path) -> None:
    database = tmp_path / "f.duckdb"
    fixture = a_fixture(
        {"orders": [{"order_id": 1, "order_date": DAY, "amount": 1.5, "status": "pending"}]}
    )
    load_inputs(database, JOB, fixture, "case.yaml")
    assert read(database, "select * from orders") == [
        (1, dt.date(2026, 2, 1), Decimal("1.500000"), "pending")
    ]
    types = read(
        database,
        "select data_type from information_schema.columns where table_name = 'orders'"
        " order by ordinal_position",
    )
    assert [row[0] for row in types] == ["BIGINT", "DATE", "DECIMAL(38,6)", "VARCHAR"]


def test_a_column_left_out_of_a_row_is_null(tmp_path: Path) -> None:
    database = tmp_path / "f.duckdb"
    load_inputs(database, JOB, a_fixture({"orders": [{"order_id": 1}]}), "case.yaml")
    assert read(database, "select * from orders") == [(1, None, None, None)]


def test_an_entity_without_rows_is_an_empty_table(tmp_path: Path) -> None:
    database = tmp_path / "f.duckdb"
    load_inputs(database, JOB, a_fixture({"orders": []}), "case.yaml")
    assert read(database, "select count(*) from orders") == [(0,)]


def test_a_column_the_reference_contract_lacks_is_a_config_error(tmp_path: Path) -> None:
    fixture = a_fixture({"orders": [{"order_id": 1, "discount": 5}]})
    with pytest.raises(ConfigError) as caught:
        load_inputs(tmp_path / "f.duckdb", JOB, fixture, "case.yaml")
    assert "discount" in str(caught.value)
    assert "case.yaml" in str(caught.value)


def test_an_inputs_entity_that_no_part_reads_is_a_config_error(tmp_path: Path) -> None:
    fixture = a_fixture({"orders": [], "returns": [{"order_id": 1}]})
    with pytest.raises(ConfigError) as caught:
        load_inputs(tmp_path / "f.duckdb", JOB, fixture, "case.yaml")
    assert "returns" in str(caught.value)


def test_a_value_that_is_not_its_type_is_a_config_error(tmp_path: Path) -> None:
    fixture = a_fixture({"orders": [{"order_id": 1, "order_date": "first of February"}]})
    with pytest.raises(ConfigError):
        load_inputs(tmp_path / "f.duckdb", JOB, fixture, "case.yaml")
