"""Accepted differences (SPEC 5.8, 11.1 step 6).

Solved when: "An invalid accepted difference fails".

An accepted difference names its case, key and measure by the names of the parity block (legacy
names) and may give the exact legacy and target values it covers. It turns one measure mismatch
into `accepted`. One whose expected values differ from the actual ones, or that covers no
difference at all, is a failure with rule `V9/accepted`.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from parity_support import (
    FEB,
    accepted,
    categories,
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
)

from harness.core.parity.compare import CaseResult

HN_OFF = [*FEB[:2], ("2026-02", "HN", Decimal("301255000"), 116)]  # 5000 VND above the legacy
EXPECTED = {"legacy": 301250000, "target": 301255000}


def accepted_failures(result: CaseResult) -> list[Any]:
    return [f for f in errors(result) if f.rule == "V9/accepted"]


def test_the_mismatch_fails_without_an_accepted_difference() -> None:
    """Guard of the tests below: the data really differs."""
    result = run(spec(), legacy(*FEB), target(*HN_OFF))
    assert not result.passed, show(result)
    assert result.measure_failures == 1


def test_a_valid_accepted_difference_makes_the_case_pass_and_counts() -> None:
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [accepted(expected=EXPECTED)])
    assert result.passed, show(result)
    assert (result.accepted_applied, result.measure_failures) == (1, 0)
    assert errors(result) == [], show(result)
    diff = diff_at(result, ReportMonth="2026-02", Region="HN")
    assert diff["status"] == "accepted"
    assert number(diff_value(diff, "NetRevenueRaw", "legacy")) == Decimal("301250000")
    assert number(diff_value(diff, "NetRevenueRaw", "target")) == Decimal("301255000")


def test_an_accepted_difference_without_expected_values_covers_the_mismatch() -> None:
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [accepted()])
    assert result.passed, show(result)
    assert result.accepted_applied == 1


def test_expected_values_compare_as_numbers() -> None:
    """`expected` holds JSON numbers; the engine returns decimals with a scale."""
    right = [*FEB[:2], ("2026-02", "HN", Decimal("301255000.000000"), 116)]
    result = run(spec(), legacy(*FEB), target(*right), [accepted(expected=EXPECTED)])
    assert result.passed, show(result)


def test_an_accepted_difference_with_other_target_value_fails() -> None:
    wrong = {"legacy": 301250000, "target": 301254000}
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [accepted(expected=wrong)])
    assert not result.passed, show(result)
    assert accepted_failures(result), show(result)
    assert result.accepted_applied == 0


def test_an_accepted_difference_with_other_legacy_value_fails() -> None:
    wrong = {"legacy": 301249000, "target": 301255000}
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [accepted(expected=wrong)])
    assert not result.passed, show(result)
    assert accepted_failures(result), show(result)


def test_an_accepted_difference_that_covers_no_difference_fails() -> None:
    """The case itself is clean: the stale acceptance is what fails it."""
    result = run(spec(), legacy(*FEB), target(*FEB), [accepted(expected=EXPECTED)])
    assert not result.passed, show(result)
    assert rules(result) == {"V9/accepted"}, show(result)
    assert result.accepted_applied == 0
    assert categories(result) == set(), "an invalid acceptance is not a diagnosis category"


def test_an_accepted_difference_for_another_key_does_not_apply_and_fails() -> None:
    other = accepted(key={"ReportMonth": "2026-02", "Region": "DN"})
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [other])
    assert not result.passed, show(result)
    assert result.measure_failures == 1
    assert result.accepted_applied == 0
    assert accepted_failures(result), show(result)


def test_an_accepted_difference_for_another_measure_does_not_apply_and_fails() -> None:
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [accepted("OrderCount")])
    assert not result.passed, show(result)
    assert result.measure_failures == 1
    assert accepted_failures(result), show(result)


def test_an_accepted_difference_of_another_case_does_not_apply() -> None:
    """Judged when its own case runs, not here: no `V9/accepted` in this case."""
    elsewhere = accepted(case="h1_2026", expected=EXPECTED)
    result = run(spec(), legacy(*FEB), target(*HN_OFF), [elsewhere])
    assert not result.passed, show(result)
    assert result.measure_failures == 1
    assert result.accepted_applied == 0
    assert not accepted_failures(result), show(result)


def test_one_accepted_difference_does_not_hide_a_second_mismatch() -> None:
    right = [FEB[0], ("2026-02", "HCM", Decimal("512800900"), 173), HN_OFF[2]]
    result = run(spec(), legacy(*FEB), target(*right), [accepted(expected=EXPECTED)])
    assert not result.passed, show(result)
    assert (result.accepted_applied, result.measure_failures) == (1, 1)
    assert diff_at(result, Region="HCM")["status"] == "measure_mismatch"
    assert diff_at(result, Region="HN")["status"] == "accepted"
