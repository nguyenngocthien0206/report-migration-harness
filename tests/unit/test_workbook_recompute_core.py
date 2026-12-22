"""Pure parts of the pivot recompute (SPEC 6.4): keys, numbers, aggregations, calculated fields.

The workbook tests run recompute on the 8 demo workbooks; these cover the cases they do not reach.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest

from harness.core.workbook.recompute import (
    PivotData,
    evaluate,
    key,
    number,
    recompute,
    significant,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (dt.datetime(2026, 6, 30, 14, 0, 5), "2026-06-30T14:00:05"),
        (dt.date(2026, 6, 30), "2026-06-30T00:00:00"),
        (True, "true"),
        (3.0, "3"),
        (2.5, "2.5"),
        (None, ""),
        ("GIFT", "GIFT"),
    ],
)
def test_key_is_the_text_cells_and_cache_items_share(value: Any, expected: str) -> None:
    assert key(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, None),
        (None, None),
        (7, Decimal(7)),
        (0.1, Decimal("0.1")),
        (Decimal("1.50"), Decimal("1.50")),
        ("12", None),
    ],
)
def test_number_reads_only_saved_numbers(value: Any, expected: Decimal | None) -> None:
    assert number(value) == expected


def test_significant_keeps_fifteen_digits() -> None:
    assert significant(Decimal("12345.67890123456789")) == Decimal("12345.6789012346")
    assert significant(Decimal(0)) == Decimal(0)


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("=A + B * 2", Decimal(13)),
        ("(A + B) * 2", Decimal(18)),
        ("A ^ 2 - -B", Decimal(29)),
        ("2 ^ 3 ^ 2", Decimal(512)),
        ("'Net revenue' / 2", Decimal("2.5")),
        ("'it''s' + 1", Decimal(2)),
        ("Missing + 1", Decimal(1)),
        ("A / 0", None),
        ("(A + B", None),
        ("A B", None),
        ("A + ", None),
        ("A & B", None),
        ("10 ^ 999999999", None),
        ("(" * 5000 + "1" + ")" * 5000, None),
    ],
)
def test_evaluate_calculated_fields(formula: str, expected: Decimal | None) -> None:
    sums = {"A": Decimal(5), "B": Decimal(4), "Net revenue": Decimal(5), "it's": Decimal(1)}
    assert evaluate(formula, sums) == expected


def _pivot(aggregation: str, values: list[Any], show_as: str = "normal") -> PivotData:
    """A pivot with one data field and no row or column fields: one cell, the grand total."""
    saved: dict[str, Any] = {"value": None}
    return PivotData(
        name="pvt",
        sheet="Bao cao",
        fields=["Amount"],
        formulas={},
        items={},
        hidden={},
        rows=[],
        columns=[],
        data=[(0, aggregation, show_as)],
        row_items=[],
        column_items=[],
        records=[{"Amount": value} for value in values],
        cached=lambda down, across: saved["value"],
        cell_name=lambda down, across: "A1",
    )


@pytest.mark.parametrize(
    ("aggregation", "expected"),
    [
        ("sum", 9),
        ("count", 4),
        ("countNums", 3),
        ("average", 3),
        ("max", 5),
        ("min", 1),
        ("product", 15),
    ],
)
def test_each_aggregation_is_recomputed(aggregation: str, expected: int) -> None:
    pivot = _pivot(aggregation, [1, 3, 5, "x", None])
    pivot.cached = lambda down, across: expected
    result = recompute(pivot)
    assert (result.compared, result.mismatches, result.skipped) == (1, [], None)


def test_a_wrong_saved_value_is_a_mismatch() -> None:
    pivot = _pivot("sum", [1, 2])
    pivot.cached = lambda down, across: 4
    result = recompute(pivot)
    assert [(m.cell, m.cached, m.recomputed) for m in result.mismatches] == [("A1", 4, 3.0)]


def test_no_numbers_give_an_empty_cell() -> None:
    pivot = _pivot("sum", ["x"])
    pivot.cached = lambda down, across: ""
    assert recompute(pivot).mismatches == []


@pytest.mark.parametrize(
    ("aggregation", "show_as"), [("stdDev", "normal"), ("sum", "percentOfTotal")]
)
def test_what_is_not_recomputed_is_skipped_with_a_reason(aggregation: str, show_as: str) -> None:
    result = recompute(_pivot(aggregation, [1], show_as))
    assert result.compared == 0
    assert result.skipped is not None and aggregation in result.skipped
