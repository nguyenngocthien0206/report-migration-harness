"""Hints by Appendix D category (SPEC 11.1 step 8, Appendix D).

One vector per category, tried in this order, first match wins:
grain, binding, time, units_currency, rounding, nulls, reference_data, filters.
A case that fits two categories gets the earlier one. `legacy_bug` is never a category: the hint of
a single remaining mismatch says to prove a legacy bug and propose an accepted difference.

The last group replays the shapes that the RET-001 wrong transforms give on the demo data
(`tests/golden/wrong_transforms/RET-001/`): the mart values come as `decimal(38,6)`, the way the
reference engine returns them, and the legacy values are the Excel ROUND column of
`tests/golden/legacy/RET-001/<case>.report.csv`.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from parity_support import (
    CATEGORIES,
    FEB,
    LEGACY_COLUMNS,
    TARGET_COLUMNS,
    Row,
    categories,
    errors,
    golden_rows,
    legacy,
    run,
    show,
    spec,
    target,
    tolerance,
)

from harness.core.parity.compare import CaseResult
from harness.core.parity.hints import Difference, classify

SIX = Decimal("0.000001")


def assert_category(result: CaseResult, category: str) -> None:
    """The case fails, and its failing findings name exactly one category: this one."""
    assert category in CATEGORIES
    assert not result.passed, show(result)
    assert categories(result) == {category}, show(result)
    for finding in errors(result):
        assert finding.rule.startswith("V9/"), show(result)
        assert finding.message.strip(), show(result)
        assert finding.hint.strip(), show(result)


def scaled(rows: list[Row], factor: Any, places: str = "1") -> list[Row]:
    """Rows whose net revenue is multiplied by a factor and rounded."""
    return [
        (m, r, (Decimal(str(revenue)) * Decimal(str(factor))).quantize(Decimal(places)), c)
        for m, r, revenue, c in rows
    ]


# --- 1. grain -----------------------------------------------------------------------------------


def test_grain_duplicate_keys() -> None:
    result = run(spec(), legacy(*FEB, FEB[0]), target(*FEB))
    assert_category(result, "grain")


def test_grain_comes_before_binding_and_filters() -> None:
    right = [*FEB[1:], FEB[1]]  # DN missing, HCM twice
    result = run(spec(), legacy(*FEB), target(*right), binding_diverged=True)
    assert_category(result, "grain")


# --- 2. binding ---------------------------------------------------------------------------------


def test_binding_divergence_is_reported_as_binding() -> None:
    right = scaled(list(FEB), "0.5")  # would be filters on its own: every row lower
    result = run(spec(), legacy(*FEB), target(*right), binding_diverged=True)
    assert_category(result, "binding")


def test_binding_comes_before_units_currency() -> None:
    right = scaled(list(FEB), "1.1")
    result = run(spec(), legacy(*FEB), target(*right), binding_diverged=True)
    assert_category(result, "binding")


def test_a_passing_case_names_no_category_even_when_bindings_diverged() -> None:
    result = run(spec(), legacy(*FEB), target(*FEB), binding_diverged=True)
    assert categories(result) == set(), show(result)


# --- 3. time ------------------------------------------------------------------------------------

PERIODS = {"Period": "period", "Region": "region"}


@pytest.mark.parametrize(
    ("earlier", "later"),
    [
        ("2026-01", "2026-02"),
        ("2025-12", "2026-01"),  # across a year
        ("2026-01-31", "2026-02-01"),
        (dt.date(2026, 2, 28), dt.date(2026, 3, 1)),
    ],
)
def test_time_rows_moved_to_the_adjacent_period(earlier: Any, later: Any) -> None:
    """The key is missing in one period and extra in the next one, with the same totals."""
    columns_l = ("Period", "Region", "NetRevenueRaw", "OrderCount")
    columns_t = ("period", "region", "net_revenue", "order_count")
    stable = (later, "HCM", Decimal("900"), 9)  # same period type in every row
    left = legacy((earlier, "HN", Decimal("1000"), 4), stable, columns=columns_l)
    right = target((later, "HN", Decimal("1000"), 4), stable, columns=columns_t)
    result = run(spec(keys=PERIODS), left, right)
    assert_category(result, "time")


def test_time_comes_before_filters() -> None:
    """Missing and extra keys fit filters too; adjacent periods with equal totals are time."""
    left = legacy(("2026-02", "DN", Decimal("100"), 2), ("2026-03", "HN", Decimal("50"), 1))
    right = target(("2026-03", "DN", Decimal("100"), 2), ("2026-03", "HN", Decimal("50"), 1))
    assert_category(run(spec(), left, right), "time")


def test_periods_that_are_not_adjacent_are_filters_not_time() -> None:
    left = legacy(("2026-01", "HN", Decimal("1000"), 4))
    right = target(("2026-03", "HN", Decimal("1000"), 4))
    assert_category(run(spec(), left, right), "filters")


def test_adjacent_periods_whose_totals_differ_are_filters_not_time() -> None:
    left = legacy(("2026-01", "HN", Decimal("1000"), 4))
    right = target(("2026-02", "HN", Decimal("3000"), 9))
    assert_category(run(spec(), left, right), "filters")


# --- 4. units and currency ----------------------------------------------------------------------


@pytest.mark.parametrize("ratio", ["1.1", "1000", "0.001", "100", "0.01"])
def test_units_currency_constant_ratio(ratio: str) -> None:
    right = scaled(list(FEB), ratio)
    assert_category(run(spec(), legacy(*FEB), target(*right)), "units_currency")


def test_units_currency_ratio_one_over_one_point_one() -> None:
    right = [
        (m, r, (revenue / Decimal("1.1")).quantize(Decimal("1")), c) for m, r, revenue, c in FEB
    ]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "units_currency")


def test_units_currency_hint_names_the_ratio() -> None:
    right = scaled(list(FEB), "1.1")
    result = run(spec(), legacy(*FEB), target(*right))
    assert any("1.1" in f"{f.message} {f.hint}" for f in errors(result)), show(result)


def test_units_currency_comes_before_rounding_and_filters() -> None:
    """10 -> 11 on every row: one unit each (rounding), all one way (filters), ratio 1.1."""
    left = legacy(*[(m, r, Decimal("10"), c) for m, r, _, c in FEB])
    right = target(*[(m, r, Decimal("11"), c) for m, r, _, c in FEB])
    assert_category(run(tolerance(abs_tolerance=0), left, right), "units_currency")


def test_a_ratio_that_varies_is_not_units_currency() -> None:
    """Every row is higher by a different share: filters (the shape of cancelled_included)."""
    right = [
        ("2026-02", "DN", Decimal("137895205"), 59),
        ("2026-02", "HCM", Decimal("581959258"), 198),
        ("2026-02", "HN", Decimal("316494465"), 125),
    ]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "filters")


# Rates of USD in VND, as MKT-001 `previous_month_rate` takes them: that of May for June.
SPEND = (("DN", "1109.80"), ("HCM", "1420.75"), ("HN", "96.10"))


def converted(rate: str, revenue: str = "9000000") -> list[Row]:
    """Spend in dollars at a rate, and the return on it, which moves the other way."""
    rows = []
    for region, dollars in SPEND:
        spend = (Decimal(dollars) * Decimal(rate)).quantize(Decimal("0.01"))
        rows.append(("2026-06", region, spend, (Decimal(revenue) / spend).quantize(SIX)))
    return rows


def test_units_currency_the_rate_of_another_month() -> None:
    """One factor on every value of a column, but none of the known ones (Q-126)."""
    result = run(spec(), legacy(*converted("25745")), target(*converted("25582")))
    assert_category(result, "units_currency")
    assert any("0.993669" in f.hint for f in errors(result)), show(result)


def test_two_values_with_one_factor_may_be_an_accident() -> None:
    left, right = converted("25745")[:2], converted("25582")[:2]
    assert_category(run(spec(), legacy(*left), target(*right)), "filters")


def test_equal_values_or_few_digits_show_no_rate() -> None:
    """The same change three times is one change, and 3 to 4 fits many factors."""
    same = [("2026-02", r, Decimal("35000"), 1) for r in ("DN", "HCM", "HN")]
    right = [(m, r, Decimal("33000"), c) for m, r, _, c in same]
    assert_category(run(tolerance(abs_tolerance=0), legacy(*same), target(*right)), "filters")
    few = [(r, Decimal(a), Decimal(b)) for r, a, b in (("DN", 3, 4), ("HCM", 4, 5), ("HN", 5, 7))]
    left = [("2026-02", r, a, 1) for r, a, _ in few]
    right = [("2026-02", r, b, 1) for r, _, b in few]
    result = run(tolerance(abs_tolerance=0), legacy(*left), target(*right))
    assert "units_currency" not in categories(result), show(result)


def test_one_value_with_another_factor_is_not_units_currency() -> None:
    left, right = converted("25745"), converted("25582")
    right[1] = (*right[1][:2], right[1][2] - 100000, right[1][3])
    assert_category(run(spec(), legacy(*left), target(*right)), "filters")


@pytest.mark.parametrize("factor", ["2", "3", "7", "0.5", "1.5", "0.75", "0.142857142857"])
def test_a_factor_that_rows_give_is_not_units_currency(factor: str) -> None:
    """Rows that a join doubles look like this, and no rate does."""
    right = scaled(list(FEB), factor)
    assert_category(run(spec(), legacy(*FEB), target(*right)), "filters")


# --- 5. rounding --------------------------------------------------------------------------------


def test_rounding_one_unit_of_the_scale() -> None:
    left = legacy(("2026-02", "DN", Decimal("100.00"), 1), ("2026-02", "HN", Decimal("250.50"), 2))
    right = target(("2026-02", "DN", Decimal("100.01"), 1), ("2026-02", "HN", Decimal("250.49"), 2))
    assert_category(run(tolerance(abs_tolerance=0), left, right), "rounding")


def test_rounding_integers_by_one() -> None:
    left = legacy(("2026-02", "DN", Decimal("100"), 1), ("2026-02", "HN", Decimal("250"), 2))
    right = target(("2026-02", "DN", Decimal("101"), 1), ("2026-02", "HN", Decimal("249"), 2))
    assert_category(run(tolerance(abs_tolerance=0), left, right), "rounding")


def test_rounding_comes_before_filters() -> None:
    """Every row is one unit higher: all in one direction, but small."""
    right = [(m, r, revenue + 1, c) for m, r, revenue, c in FEB]
    assert_category(run(tolerance(abs_tolerance=0), legacy(*FEB), target(*right)), "rounding")


def test_one_dropped_order_is_not_rounding() -> None:
    """20 000 VND and one order missing from a month of 301 million: small in share, but a row
    went missing, so it is a filter (ROUNDING_SHARE is one millionth)."""
    right = [*FEB[:2], ("2026-02", "HN", Decimal("301230000"), 115)]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "filters")


def test_whole_numbers_that_differ_by_one_are_not_rounding() -> None:
    """Nobody rounds a count or a rank: one less is a row that went missing."""
    right = [*FEB[:2], ("2026-02", "HN", Decimal("301250000"), 115)]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "filters")


def test_values_that_changed_places_point_at_the_ties() -> None:
    left = legacy(("2026-02", "DN", Decimal("5"), 1), ("2026-02", "HN", Decimal("5"), 2))
    right = target(("2026-02", "DN", Decimal("5"), 2), ("2026-02", "HN", Decimal("5"), 1))
    result = run(spec(), left, right)
    assert_category(result, "filters")
    assert any("breaks ties" in f.hint for f in errors(result)), show(result)


# --- 6. nulls: null on one side, a value on the other --------------------------------------------


def test_nulls_null_on_one_side_a_value_on_the_other() -> None:
    left = legacy(*FEB[:2], ("2026-02", "HN", Decimal("301250000"), 116))
    right = target(*FEB[:2], ("2026-02", "HN", None, 116))
    assert_category(run(spec(), left, right), "nulls")


def test_nulls_null_against_zero() -> None:
    left = legacy(*FEB[:2], ("2026-02", "HN", Decimal("0"), 0))
    right = target(*FEB[:2], ("2026-02", "HN", None, None))
    assert_category(run(spec(), left, right), "nulls")


def test_nulls_empty_against_null_in_an_attribute() -> None:
    columns_l = ("ReportMonth", "Region", "RegionName", "NetRevenueRaw", "OrderCount")
    columns_t = ("report_month", "region", "region_name", "net_revenue", "order_count")
    left = legacy(("2026-02", "HN", "", Decimal("5"), 1), columns=columns_l)
    right = target(("2026-02", "HN", None, Decimal("5"), 1), columns=columns_t)
    parity = spec(attributes={"RegionName": "region_name"})
    assert_category(run(parity, left, right), "nulls")


# --- 7. reference data --------------------------------------------------------------------------


@pytest.mark.parametrize("bucket", ["OTHER", "UNKNOWN"])
def test_reference_data_extra_bucket_key(bucket: str) -> None:
    right = [*FEB, ("2026-02", bucket, Decimal("1234"), 3)]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "reference_data")


def test_reference_data_bucket_missing_in_the_target() -> None:
    left = [*FEB, ("2026-02", "UNKNOWN", Decimal("1234"), 3)]
    assert_category(run(spec(), legacy(*left), target(*FEB)), "reference_data")


def orders(*channels: str) -> list[Row]:
    """One order per channel; the order is the region of the usual columns."""
    return [(channel, f"WEB-{n}", Decimal("500"), 1) for n, channel in enumerate(channels)]


def test_reference_data_rows_that_leave_the_bucket() -> None:
    """The shape of TEL-003 `raw_channel`: every row that moves was in the bucket (Q-126)."""
    left, right = orders("OTHER", "OTHER", "SEARCH"), orders("KIOSK9", "SEARCH", "SEARCH")
    assert_category(run(spec(), legacy(*left), target(*right)), "reference_data")


def test_rows_that_move_between_real_values_too_are_filters() -> None:
    """The shape of MKT-002 `any_age`: another lookback changes known channels as well."""
    left, right = orders("UNKNOWN", "DIRECT", "SEARCH"), orders("SEARCH", "VIDEO", "SEARCH")
    result = run(spec(), legacy(*left), target(*right))
    assert_category(result, "filters")
    assert any("UNKNOWN moved too" in f.hint for f in errors(result)), show(result)


# --- 8. filters ---------------------------------------------------------------------------------


def test_filters_missing_key() -> None:
    result = run(spec(), legacy(*FEB), target(*FEB[1:]))
    assert_category(result, "filters")
    assert any("DN" in f"{f.message} {f.hint}" for f in errors(result)), show(result)


def test_filters_every_measure_lower() -> None:
    """The shape of pending_excluded on 2026-02."""
    right = [
        ("2026-02", "DN", Decimal("111772990"), 48),
        ("2026-02", "HCM", Decimal("463898983"), 159),
        ("2026-02", "HN", Decimal("278025839"), 107),
    ]
    assert_category(run(spec(), legacy(*FEB), target(*right)), "filters")


# --- legacy bug: never a category, a hint on a single remaining mismatch -------------------------


def test_a_single_remaining_mismatch_suggests_proving_a_legacy_bug() -> None:
    right = [*FEB[:2], ("2026-02", "HN", Decimal("301255000"), 116)]
    result = run(spec(), legacy(*FEB), target(*right))
    assert not result.passed, show(result)
    assert "legacy_bug" not in categories(result)
    assert not [f for f in result.findings if f.rule == "V9/legacy_bug"], show(result)
    text = " ".join(f.hint.lower() for f in errors(result))
    assert "legacy" in text and "accepted difference" in text, show(result)


def test_a_passing_case_has_no_hint_category() -> None:
    assert categories(run(spec(), legacy(*FEB), target(*FEB))) == set()


# --- shapes of the RET-001 wrong transforms on the demo data -------------------------------------

# `harness.core.parity.wrong` must give these categories in V9 (criterion 4); see the goldens.
ROUND_PER_ROW = (
    ("2026-01", "DN", 277587499, 55),
    ("2026-01", "HCM", 811667949, 157),
    ("2026-01", "HN", 552234237, 107),
    ("2026-02", "DN", 120449998, 51),
    ("2026-02", "HCM", 512799998, 173),
    ("2026-02", "HN", 301250001, 116),
    ("2026-03", "DN", 242779108, 57),
    ("2026-03", "HCM", 1034685150, 199),
    ("2026-03", "HN", 523840608, 101),
    ("2026-04", "DN", 279995599, 53),
    ("2026-04", "HCM", 731260638, 164),
    ("2026-04", "HN", 655745467, 129),
    ("2026-05", "DN", 351421717, 62),
    ("2026-05", "HCM", 951538311, 191),
    ("2026-05", "HN", 613039161, 122),
    ("2026-06", "DN", 285755321, 59),
    ("2026-06", "HCM", 846036001, 162),
    ("2026-06", "HN", 583085269, 116),
)
# The month in UTC: orders at 00:00:30 Vietnam time on day 1 move to the month before; those of
# 2026-01-01 leave the case (2025-12), and nothing comes into 2026-06.
UTC_MONTH = (
    ("2026-01", "DN", 271492600, 55),
    ("2026-01", "HCM", 807200993, 157),
    ("2026-01", "HN", 551671667, 107),
    ("2026-02", "DN", 120181921, 51),
    ("2026-02", "HCM", 519971663, 173),
    ("2026-02", "HN", 312130372, 116),
    ("2026-03", "DN", 244734762, 57),
    ("2026-03", "HCM", 1026987290, 199),
    ("2026-03", "HN", 517103958, 101),
    ("2026-04", "DN", 279855622, 53),
    ("2026-04", "HCM", 734035770, 164),
    ("2026-04", "HN", 648893961, 129),
    ("2026-05", "DN", 358582568, 62),
    ("2026-05", "HCM", 951861571, 191),
    ("2026-05", "HN", 615911675, 122),
    ("2026-06", "DN", 274884454, 58),
    ("2026-06", "HCM", 842123650, 161),
    ("2026-06", "HN", 579819633, 115),
)


def as_mart(rows: tuple[tuple[str, str, int, int], ...], months: set[str]) -> list[Row]:
    """Rows as the reference engine returns the mart: net revenue as decimal(38,6)."""
    return [
        (m, r, Decimal(revenue).quantize(SIX), count)
        for m, r, revenue, count in rows
        if m in months
    ]


def golden_case(case: str, rows: tuple[tuple[str, str, int, int], ...]) -> CaseResult:
    left = golden_rows(case)
    months = {row[0] for row in left}
    return run(
        spec(normalize={"trim_strings": True}),
        legacy(*left, columns=LEGACY_COLUMNS),
        target(*as_mart(rows, months), columns=TARGET_COLUMNS),
        case=case,
    )


def test_the_golden_legacy_rows_are_read() -> None:
    assert len(golden_rows("h1_2026")) == 18
    assert len(golden_rows("feb_boundary")) == 3


@pytest.mark.parametrize("case", ["h1_2026", "feb_boundary"])
def test_round_per_row_shape_is_rounding(case: str) -> None:
    """A few VND off on sums of hundreds of millions, both ways; tolerance 1 covers some rows."""
    assert_category(golden_case(case, ROUND_PER_ROW), "rounding")


def test_utc_month_shape_is_time() -> None:
    """Amounts move between neighbouring months; order counts stay equal except at the edge."""
    assert_category(golden_case("h1_2026", UTC_MONTH), "time")


def test_utc_month_shape_names_no_earlier_category_on_the_boundary_case() -> None:
    """On one month alone the shift may look like something else, never like an earlier step."""
    result = golden_case("feb_boundary", UTC_MONTH)
    assert not result.passed, show(result)
    named = categories(result)
    assert len(named) == 1, show(result)
    (found,) = named
    assert CATEGORIES.index(found) >= CATEGORIES.index("time"), show(result)


def test_no_vat_shape_is_units_currency() -> None:
    right = [
        ("2026-02", "DN", Decimal("132495000.000000"), 51),
        ("2026-02", "HCM", Decimal("564080000.000000"), 173),
        ("2026-02", "HN", Decimal("331375000.000000"), 116),
    ]
    left = golden_rows("feb_boundary")
    assert_category(run(spec(), legacy(*left), target(*right)), "units_currency")


# --- time, seen at the edges of a period of hours (TEL-003) ---------------------------------------

SHARED = tuple((f"2026-06-01T{hour:02d}:00:00", "USSD") for hour in range(17))
HOURS = ("recharge_hour_at", "channel")


def edge(missing: list[tuple[str, str]], extra: list[tuple[str, str]], **options: Any) -> str:
    """The category for hours that only one side has. Keys hold ISO text, as `canonical` gives."""
    amounts = [{key: {"amount": Decimal(5)} for key in side} for side in (missing, extra)]
    options = {"shared": SHARED} | options
    return classify(HOURS, ("amount",), options.pop("pairs", ()), *amounts, **options)[0]


BEFORE = [("2026-05-31T17:00:00", "USSD"), ("2026-05-31T21:00:00", "OTHER")]
AFTER = [("2026-06-01T18:00:00", "USSD"), ("2026-06-01T23:00:00", "BANKING")]


def test_hours_moved_over_both_edges_of_the_period_are_time() -> None:
    assert edge(BEFORE, AFTER) == "time"
    assert edge(AFTER, BEFORE) == "time"


def test_hours_of_one_edge_only_are_no_moved_period() -> None:
    """A late load, `<` instead of `<=` and the bucket OTHER look like this too."""
    assert edge(AFTER, []) == "filters"
    assert edge([], AFTER) == "filters"
    assert edge(BEFORE, []) == "reference_data"


def test_an_hour_inside_the_period_is_no_moved_period() -> None:
    assert edge([*BEFORE, ("2026-06-01T03:00:00", "BANKING")], AFTER) == "reference_data"
    assert edge(BEFORE[:1], [*AFTER, ("2026-06-01T03:00:00", "BANKING")]) == "filters"


def test_hours_further_than_a_day_away_are_another_filter() -> None:
    assert edge(BEFORE[:1], [*AFTER, ("2026-06-03T00:00:00", "USSD")]) == "filters"


def test_both_kinds_at_the_same_edge_are_no_moved_period() -> None:
    assert edge(AFTER[:1], AFTER[1:]) == "filters"
    assert edge(BEFORE[:1], [("2026-05-31T18:00:00", "USSD"), *AFTER]) == "filters"


def test_different_values_or_nothing_in_common_say_nothing_about_edges() -> None:
    pair = Difference(SHARED[0], "amount", Decimal(5), Decimal(7))
    assert edge(BEFORE[:1], AFTER, pairs=(pair,)) == "filters"
    assert edge(BEFORE[:1], AFTER, shared=()) == "filters"
