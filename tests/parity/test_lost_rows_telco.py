"""Rows that a telco transform loses or doubles outside the parity cases are found by V13 (SPEC 25).

Parity compares the first half of 2026 of TEL-001 without the test SIMs, February and June of
TEL-002, and the first half of 2026 of TEL-003. "Numbers are conserved at every hop" (SPEC 25), so
the reconciliations have to see the rest, at every step from staging to the mart: test SIMs, the
other months of churn, and the recharges of 2025.

The mart of TEL-001 has no case of its own: it holds nothing that parity does not compare.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from estate_project import Results
from estate_support import built
from lost_rows_support import Fault, assert_only_v13_notices, run_faults
from root_migrations import TEL_002, golden_file
from verify_support import workspace

FAULTS = {
    "usage of test sims": Fault(
        "TEL-001",
        "tr.intermediate.telco.int_usage_days",
        "rec.l2.telco.usage_days",
        "kept.is_test_sim and kept.usage_date >= date '2026-04-01'",
    ),
    "usage of test sims twice": Fault(
        "TEL-001",
        "tr.intermediate.telco.int_usage_days",
        "rec.l2.telco.usage_days",
        "kept.is_test_sim and kept.usage_date >= date '2026-04-01'",
        doubled=True,
    ),
    "status on a day in April": Fault(
        "TEL-002",
        "tr.intermediate.telco.int_subscriber_daily",
        "rec.l2.telco.subscriber_daily",
        # Churn reads the first and the last day of a month, so no mart changes at all.
        "kept.snapshot_date = date '2026-04-15' and kept.subscriber_id <= 20",
    ),
    "subscribers of April": Fault(
        "TEL-002",
        "tr.intermediate.telco.int_subscriber_months",
        "rec.l2.telco.subscriber_months",
        "kept.month_start_date = date '2026-04-01' and kept.subscriber_id <= 20",
    ),
    "churn of April": Fault(
        "TEL-002",
        "tr.mart.telco.churn_monthly",
        "rec.l2.telco.churn_monthly",
        # The fixtures of V8 have a few people in April as well; the demo has dozens of each type.
        "kept.month_end_date = date '2026-04-30' and kept.opening_active_subscribers >= 50",
    ),
    "recharges of 2025": Fault(
        "TEL-003",
        "tr.intermediate.telco.int_recharge_channels",
        "rec.l2.telco.recharge_channels",
        "kept.recharge_date <= date '2025-11-15'",
    ),
    "recharges of 2025 twice": Fault(
        "TEL-003",
        "tr.intermediate.telco.int_recharge_channels",
        "rec.l2.telco.recharge_channels",
        "kept.recharge_date <= date '2025-11-15'",
        doubled=True,
    ),
    "recharge hours of 2025": Fault(
        "TEL-003",
        "tr.mart.telco.recharge_hourly",
        "rec.l2.telco.recharge_hourly",
        "kept.recharge_date <= date '2025-11-15'",
    ),
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, dict[str, Any]]]:
    """The evidence of a verify on a copy for each fault."""
    for pristine in workspace(tmp_path_factory, "lost-rows-telco"):
        yield run_faults(pristine, FAULTS)


@pytest.mark.parametrize("name", FAULTS)
def test_the_reconciliation_notices_what_parity_cannot_see(
    runs: Results[str, dict[str, Any]], name: str
) -> None:
    assert_only_v13_notices(runs[name], FAULTS[name])


def test_the_faults_are_outside_the_parity_cases() -> None:
    """Otherwise V9 would fail as well and the tests above say nothing about V13."""
    usage = {row["UsageDate"].strftime("%Y-%m") for row in built().rows("BssDB", "UsageDaily")}
    compared = {row["ReportMonth"] for row in golden_file("TEL-001", "h1_2026", "oracle")}
    assert usage == compared, "TEL-001 has a month without a parity case: add its mart here"
    first = min(row["RechargeHourUtc"] for row in golden_file("TEL-003", "h1_2026", "oracle"))
    assert first > "2025-12-31"
    ends = {row["MonthEnd"] for case in TEL_002.cases for row in TEL_002.golden(case)}
    assert ends == {"2026-02-28", "2026-06-30"}
