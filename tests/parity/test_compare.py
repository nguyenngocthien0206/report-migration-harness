"""The comparison of one parity case (SPEC 11.1 steps 4, 5 and 7).

Normalize and rename, grain, full outer join on the keys, tolerances, attributes, key mismatches
and totals. Hints by category are in `test_hints.py`, accepted differences in `test_accepted.py`.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from typing import Any

import pytest
from parity_support import (
    FEB,
    STATUSES,
    diff_at,
    diff_value,
    errors,
    legacy,
    number,
    rules,
    run,
    show,
    spec,
    target,
    tolerance,
)

from harness.core.parity.compare import CaseResult, Side

ATTRIBUTES = {"RegionName": "region_name"}
LEGACY_WITH_NAME = ("ReportMonth", "Region", "RegionName", "NetRevenueRaw", "OrderCount")
TARGET_WITH_NAME = ("report_month", "region", "region_name", "net_revenue", "order_count")


def one(value: Any, count: int = 10) -> tuple[Any, ...]:
    """One February row of HN."""
    return ("2026-02", "HN", value, count)


# --- the shape of a result ----------------------------------------------------------------------


def test_side_and_case_result_are_frozen_dataclasses() -> None:
    assert dataclasses.is_dataclass(Side)
    assert dataclasses.is_dataclass(CaseResult)
    side = legacy(*FEB)
    with pytest.raises(dataclasses.FrozenInstanceError):
        side.rows = ()  # type: ignore[misc]


def test_identical_results_pass_with_every_count() -> None:
    result = run(spec(), legacy(*FEB), target(*FEB))
    assert result.passed, show(result)
    assert result.name == "feb_boundary"
    assert (result.legacy_rows, result.target_rows, result.matched) == (3, 3, 3)
    assert (result.missing_in_target, result.missing_in_legacy) == (0, 0)
    assert (result.measure_failures, result.accepted_applied) == (0, 0)
    assert errors(result) == []
    assert result.diffs == ()


def test_rows_are_joined_on_the_keys_not_on_their_order_or_column_order() -> None:
    columns = ("order_count", "net_revenue", "region", "report_month")
    shuffled = [(row[3], row[2], row[1], row[0]) for row in reversed(FEB)]
    result = run(spec(), legacy(*FEB), target(*shuffled, columns=columns))
    assert result.passed, show(result)
    assert result.matched == 3


def test_oracle_columns_outside_the_parity_spec_are_ignored() -> None:
    columns = ("ReportMonth", "Region", "NetRevenueRaw", "OrderCount", "ExportedBy")
    rows = [(*row, "analyst-01") for row in FEB]
    result = run(spec(), legacy(*rows, columns=columns), target(*FEB))
    assert result.passed, show(result)


def test_an_empty_case_on_both_sides_passes() -> None:
    result = run(spec(), legacy(), target())
    assert result.passed, show(result)
    assert (result.legacy_rows, result.target_rows, result.matched) == (0, 0, 0)


# --- tolerance: abs(a-b) <= abs_tol or abs(a-b) <= rel_tol * max(abs(a), abs(b)) ------------------


@pytest.mark.parametrize(
    ("value", "passes"),
    [
        (Decimal("101"), True),  # the edge: the difference equals the tolerance
        (Decimal("99"), True),
        (Decimal("101.01"), False),
        (Decimal("98.99"), False),
    ],
)
def test_abs_tolerance_holds_up_to_its_edge(value: Decimal, passes: bool) -> None:
    result = run(tolerance(abs_tolerance=1), legacy(one(Decimal("100"))), target(one(value)))
    assert result.passed is passes, show(result)
    assert result.measure_failures == (0 if passes else 1)


@pytest.mark.parametrize(
    ("old", "new", "passes"),
    [
        (99, 100, True),  # 1 <= 0.01 * max(99, 100): the larger value counts, not the smaller
        (100, 99, True),  # symmetric
        (-99, -100, True),  # max of the absolute values
        (Decimal("98.99"), 100, False),  # 1.01 > 0.01 * 100
        (100, Decimal("101.02"), False),  # 1.02 > 0.01 * 101.02
    ],
)
def test_rel_tolerance_uses_the_larger_absolute_value(old: Any, new: Any, passes: bool) -> None:
    result = run(tolerance(rel_tolerance=0.01), legacy(one(old)), target(one(new)))
    assert result.passed is passes, show(result)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (Decimal("10000"), Decimal("10005")),  # fails abs 1, holds rel 0.001
        (Decimal("10"), Decimal("10.5")),  # fails rel 0.001, holds abs 1
    ],
)
def test_either_tolerance_is_enough(old: Decimal, new: Decimal) -> None:
    parity = tolerance(abs_tolerance=1, rel_tolerance=0.001)
    result = run(parity, legacy(one(old)), target(one(new)))
    assert result.passed, show(result)


def test_a_measure_without_tolerance_must_be_equal() -> None:
    """OrderCount has no tolerance in the spec: 0 applies."""
    result = run(spec(), legacy(one(Decimal("100"), 51)), target(one(Decimal("100"), 52)))
    assert not result.passed, show(result)
    assert result.measure_failures == 1
    diff = diff_at(result, ReportMonth="2026-02", Region="HN")
    assert diff["status"] == "measure_mismatch"
    assert number(diff_value(diff, "OrderCount", "legacy")) == 51
    assert number(diff_value(diff, "OrderCount", "target")) == 52


def test_a_measure_mismatch_is_counted_once_and_the_clean_keys_stay_matched() -> None:
    changed = [*FEB[:2], ("2026-02", "HN", Decimal("301250500"), 116)]
    result = run(spec(), legacy(*FEB), target(*changed))
    assert not result.passed, show(result)
    assert (result.matched, result.measure_failures) == (2, 1)
    assert (result.missing_in_target, result.missing_in_legacy) == (0, 0)
    diff = diff_at(result, ReportMonth="2026-02", Region="HN")
    assert diff["status"] == "measure_mismatch"
    assert number(diff_value(diff, "NetRevenueRaw", "legacy")) == Decimal("301250000")
    assert number(diff_value(diff, "NetRevenueRaw", "target")) == Decimal("301250500")
    assert len(result.diffs) == 1, "clean matches have no diff row"
    assert all(item.rule.startswith("V9/") for item in errors(result))


# --- normalization ------------------------------------------------------------------------------


@pytest.mark.parametrize("trim", [True, False])
def test_trim_strings_decides_whether_padded_keys_match(trim: bool) -> None:
    padded = [(month, f"{region} ", revenue, count) for month, region, revenue, count in FEB]
    parity = spec(normalize={"trim_strings": trim})
    result = run(parity, legacy(*padded), target(*FEB))
    assert result.passed is trim, show(result)
    if not trim:
        assert (result.missing_in_target, result.missing_in_legacy) == (3, 3)


@pytest.mark.parametrize("insensitive", [True, False])
def test_case_insensitive_keys_decides_whether_keys_differing_in_case_match(
    insensitive: bool,
) -> None:
    lower = [(month, region.lower(), revenue, count) for month, region, revenue, count in FEB]
    parity = spec(normalize={"case_insensitive_keys": insensitive})
    result = run(parity, legacy(*FEB), target(*lower))
    assert result.passed is insensitive, show(result)
    assert result.matched == (3 if insensitive else 0)


def named(name: Any, revenue: Any = Decimal("100")) -> tuple[Any, ...]:
    return ("2026-02", "HN", name, revenue, 10)


@pytest.mark.parametrize(
    ("old", "new", "normalize", "passes"),
    [
        ("Ha Noi", "Ha Noi", {}, True),
        ("Ha Noi", "Ha Noi 1", {}, False),
        ("Ha Noi ", "Ha Noi", {"trim_strings": True}, True),
        ("Ha Noi ", "Ha Noi", {"trim_strings": False}, False),
        (None, "", {"null_equals_empty": True}, True),
        (None, "", {"null_equals_empty": False}, False),
        ("", None, {"null_equals_empty": True}, True),
        ("ha noi", "Ha Noi", {"case_insensitive_keys": True}, False),  # keys only, not attributes
    ],
)
def test_attributes_are_compared_exactly_after_normalization(
    old: Any, new: Any, normalize: dict[str, bool], passes: bool
) -> None:
    parity = spec(attributes=ATTRIBUTES, normalize=normalize)
    left = legacy(named(old), columns=LEGACY_WITH_NAME)
    right = target(named(new), columns=TARGET_WITH_NAME)
    result = run(parity, left, right)
    assert result.passed is passes, show(result)
    if not passes:
        assert diff_at(result, ReportMonth="2026-02", Region="HN")["status"] in STATUSES


# --- grain --------------------------------------------------------------------------------------


@pytest.mark.parametrize("side", ["legacy", "target"])
def test_a_duplicate_key_is_a_grain_violation(side: str) -> None:
    doubled = [*FEB, FEB[2]]
    left = legacy(*(doubled if side == "legacy" else FEB))
    right = target(*(doubled if side == "target" else FEB))
    result = run(spec(), left, right)
    assert not result.passed, show(result)
    assert "V9/grain" in rules(result), show(result)


def test_keys_that_become_equal_after_normalization_are_duplicates() -> None:
    """Normalize comes before the grain check (SPEC 11.1 step 4)."""
    rows = [*FEB, ("2026-02", "HN ", Decimal("5"), 1)]
    result = run(spec(normalize={"trim_strings": True}), legacy(*rows), target(*FEB))
    assert "V9/grain" in rules(result), show(result)
    assert not result.passed


# --- key mismatches -----------------------------------------------------------------------------


def test_keys_on_one_side_only_are_counted_and_listed() -> None:
    right = [*FEB[1:], ("2026-02", "HUE", Decimal("7"), 1)]
    result = run(spec(max_key_mismatch=5), legacy(*FEB), target(*right))
    assert (result.missing_in_target, result.missing_in_legacy, result.matched) == (1, 1, 2)
    assert diff_at(result, Region="DN")["status"] == "missing_in_target"
    assert diff_at(result, Region="HUE")["status"] == "missing_in_legacy"
    assert number(diff_value(diff_at(result, Region="DN"), "NetRevenueRaw", "target")) is None
    assert number(diff_value(diff_at(result, Region="HUE"), "OrderCount", "legacy")) is None


@pytest.mark.parametrize(
    ("allowed", "extra", "passes"),
    [
        (0, False, False),  # one missing key is above 0
        (1, False, True),
        (1, True, False),  # missing_in_target + missing_in_legacy = 2
        (2, True, True),
    ],
)
def test_max_key_mismatch_counts_keys_missing_on_either_side(
    allowed: int, extra: bool, passes: bool
) -> None:
    right = [*FEB[1:], *([("2026-02", "HUE", Decimal("7"), 1)] if extra else [])]
    result = run(spec(max_key_mismatch=allowed), legacy(*FEB), target(*right))
    assert result.passed is passes, show(result)


# --- totals -------------------------------------------------------------------------------------


def test_totals_sum_every_row_of_each_side_by_legacy_measure_name() -> None:
    right = [*FEB[1:], ("2026-02", "HUE", Decimal("7"), 1)]
    result = run(spec(max_key_mismatch=5), legacy(*FEB), target(*right))
    assert set(result.totals) == {"NetRevenueRaw", "OrderCount"}
    old, new = result.totals["NetRevenueRaw"]
    assert number(old) == Decimal("934500000")
    assert number(new) == Decimal("814050007")
    assert tuple(number(v) for v in result.totals["OrderCount"]) == (340, 290)


@pytest.mark.parametrize("fail_on_total", [True, False])
def test_a_total_difference_fails_only_with_fail_on_total(fail_on_total: bool) -> None:
    """Every row is within its tolerance of 1; the total is 3 off."""
    shifted = [(m, r, revenue + 1, c) for m, r, revenue, c in FEB]
    parity = spec(fail_on_total=fail_on_total)
    result = run(parity, legacy(*FEB), target(*shifted))
    assert result.measure_failures == 0, show(result)
    assert result.passed is not fail_on_total, show(result)
    assert ("V9/total" in rules(result)) is fail_on_total, show(result)
    old, new = result.totals["NetRevenueRaw"]
    assert number(new) - number(old) == 3  # type: ignore[operator]


def test_equal_totals_pass_with_fail_on_total() -> None:
    result = run(spec(fail_on_total=True), legacy(*FEB), target(*FEB))
    assert result.passed, show(result)
    assert errors(result) == []
