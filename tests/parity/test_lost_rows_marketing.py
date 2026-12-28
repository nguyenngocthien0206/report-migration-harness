"""Rows that a marketing transform loses or doubles outside the parity cases are found by V13.

"Numbers are conserved at every hop" (SPEC 25). Parity compares every month of MKT-001 but
April, and the orders of MKT-002 but never the daily mart, so the reconciliations have to see the
spend and the revenue of April, the spend of draft campaigns, and the days. The report of MKT-002
adds up the daily mart, so V14 sees the lost days as well.

`mart.marketing.order_channels` has no fault of its own: parity compares every order that exists.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from estate_project import Results
from estate_support import built
from lost_rows_support import Fault, assert_v13_notices, run_faults
from marketing_answers import campaign_rows, channel_rows, spend_rows, touch_rows
from root_migrations import MKT_001, MKT_002
from verify_support import workspace

SPEND = "tr.intermediate.marketing.int_campaign_spend"
TOUCHES = "tr.intermediate.marketing.int_order_touches"
CAMPAIGNS = "tr.mart.marketing.campaign_roas_monthly"
DAILY = "tr.mart.marketing.channel_conversions_daily"
# The fixtures of V8 have a few rows in the first half of April as well, with small amounts.
LATE_APRIL = "between date '2026-04-15' and date '2026-04-30'"
FAULTS = {
    "spend of late April": Fault(
        "MKT-001",
        SPEND,
        "rec.l2.marketing.campaign_spend_status",
        f"kept.spend_date {LATE_APRIL}",
    ),
    "spend of late April twice": Fault(
        "MKT-001",
        SPEND,
        "rec.l2.marketing.campaign_spend_status",
        f"kept.spend_date {LATE_APRIL}",
        doubled=True,
    ),
    "spend of the draft campaign": Fault(
        "MKT-001",
        SPEND,
        "rec.l2.marketing.campaign_spend_status",
        # No mart shows it, in any month.
        "kept.campaign_status = 'DRAFT'",
    ),
    "orders of late April": Fault(
        "MKT-001",
        TOUCHES,
        "rec.l2.marketing.order_touches",
        f"kept.conversion_date {LATE_APRIL}",
    ),
    "campaigns with spend in April": Fault(
        "MKT-001",
        CAMPAIGNS,
        "rec.l2.marketing.campaign_roas_monthly",
        "kept.report_month = '2026-04' and kept.spend_usd >= 1000",
    ),
    "campaigns with revenue only in April": Fault(
        "MKT-001",
        CAMPAIGNS,
        "rec.l2.marketing.campaign_revenue",
        "kept.report_month = '2026-04' and kept.campaign_code in ('CP002', 'CP005')",
    ),
    "days of late April": Fault(
        "MKT-002",
        DAILY,
        "rec.l2.marketing.channel_conversions_daily",
        f"kept.conversion_date {LATE_APRIL}",
        reported=True,
    ),
    "days of late April twice": Fault(
        "MKT-002",
        DAILY,
        "rec.l2.marketing.channel_conversions_daily",
        f"kept.conversion_date {LATE_APRIL}",
        doubled=True,
        reported=True,
    ),
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, dict[str, Any]]]:
    """The evidence of a verify on a copy for each fault."""
    for pristine in workspace(tmp_path_factory, "lost-rows-marketing", api=True):
        yield run_faults(pristine, FAULTS)


@pytest.mark.parametrize("name", FAULTS)
def test_the_reconciliation_notices_what_parity_cannot_see(
    runs: Results[str, dict[str, Any]], name: str
) -> None:
    assert_v13_notices(runs[name], FAULTS[name])


def test_the_faults_are_outside_the_parity_cases() -> None:
    """Otherwise V9 would fail as well and the tests above say nothing about V13."""
    months = {row["SpendMonth"] for case in MKT_001.cases for row in MKT_001.golden(case)}
    assert "2026-04" not in months
    orders = {row["OrderID"] for case in MKT_002.cases for row in MKT_002.golden(case)}
    everyone = {row["OrderID"] for row in built().rows("MktDB", "Conversion")}
    assert orders == everyone, "MKT-002 has an order without a parity case: add its mart here"


def test_every_fault_has_rows() -> None:
    """A fault that loses nothing would blame a reconciliation that is right."""
    april = [row for row in campaign_rows() if row["report_month"] == "2026-04"]
    assert [row for row in april if row["spend_usd"] >= 1000]
    codes = {row["campaign_code"]: row for row in april}
    assert all(
        codes[code]["attributed_revenue"] > 0 and codes[code]["spend_usd"] == 0
        for code in ("CP002", "CP005")
    )
    late = [
        [row for row in rows if (row[name].month, row[name].day >= 15) == (4, True)]
        for rows, name in (
            (spend_rows(), "spend_date"),
            (touch_rows(), "conversion_date"),
            (channel_rows(), "conversion_date"),
        )
    ]
    assert all(late)
    assert [row for row in spend_rows() if row["campaign_status"] == "DRAFT"]
