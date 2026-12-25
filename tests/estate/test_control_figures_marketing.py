"""The control figures of the marketing migrations are the numbers of the demo estate (SPEC 25.3).

Solved when (`marketing-pack`): "`harness verify MKT-001` and `MKT-002` pass V1 to V9 and V13", with
control figures. A figure is an oracle: it comes from the business and never from a mart. Here the
business is synthetic, so its numbers are computed in Python from the source rows
(`marketing_answers.py`). A wrong figure would make a right mart fail L4, or the owner sign a wrong
number. MKT-001 has no parity case in April. That of MKT-002 compares orders and never the daily
mart, which the web sales close is for.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

import pytest
from control_figure_checks import Close, FigureChecks
from estate_support import GOLDEN
from marketing_answers import (
    campaign_rows,
    channel_rows,
    order_rows,
    rate_rows,
    spend_rows,
    touch_rows,
)
from telco_answers import read_csv

CLOSES = {
    close.file: close
    for close in (
        Close(
            "campaign_close/2026-04.yaml",
            "MKT-001",
            campaign_rows,
            frozenset({"report_month", "campaign_code"}),
            {"spend": "VND", "attributed_revenue": "VND"},
        ),
        Close(
            "web_sales_close/2026-04.yaml",
            "MKT-002",
            channel_rows,
            frozenset({"report_month", "conversion_date", "channel"}),
            {"order_count": None, "revenue": "VND"},
        ),
    )
}


class TestMarketingFigures(FigureChecks):
    """The campaign close and the web sales close of April 2026."""

    closes = CLOSES


# --- the helper itself, against the golden answers of the legacy objects --------------------------


@pytest.mark.parametrize("case", ["feb_2026", "jun_2026"])
def test_the_campaigns_equal_the_report(case: str) -> None:
    golden = read_csv(GOLDEN / "MKT-001" / f"{case}.report.csv")
    month = golden[0]["SpendMonth"]
    mine = {row["campaign_code"]: row for row in campaign_rows() if row["report_month"] == month}
    assert len(mine) == len(golden) == 9
    for row in golden:
        found = mine[row["CampaignCode"]]
        assert (found["campaign_name"], found["status"]) == (row["CampaignName"], row["StatusCode"])
        assert found["spend_usd"] == Decimal(row["SpendUSD"])
        assert found["spend"] == Decimal(row["SpendVND"])
        assert found["attributed_revenue"] == Decimal(row["RevenueVND"])
        assert found["roas"] == (Decimal(row["ROAS"]) if row["ROAS"] else None)


@pytest.mark.parametrize("case", ["feb_boundary", "h1_2026"])
def test_the_channels_equal_the_report(case: str) -> None:
    months = {"2026-02"} if case == "feb_boundary" else {r["report_month"] for r in channel_rows()}
    found: dict[str, list[Any]] = defaultdict(lambda: [0, Decimal(0)])
    for row in channel_rows():
        if row["report_month"] in months:
            found[row["channel"]][0] += row["order_count"]
            found[row["channel"]][1] += row["revenue"]
    assert found == {
        row["Channel"]: [int(row["OrderCount"]), Decimal(row["RevenueVND"])]
        for row in read_csv(GOLDEN / "MKT-002" / f"{case}.report.csv")
    }


def test_the_touches_give_both_reports_again() -> None:
    """The touches are searched a second time, so they have to agree with the two legacy rules."""
    days_7, days_30 = 7 * 86400, 30 * 86400
    revenue: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    channels = {}
    for row in touch_rows():

        def within(column: str, seconds: int, row: dict[str, Any] = row) -> bool:
            touch = row[column]
            return bool(touch and (row["converted_at"] - touch).total_seconds() <= seconds)

        if within("last_campaign_touch_at", days_7):
            month = row["conversion_date"].strftime("%Y-%m")
            revenue[month, row["last_campaign_code"]] += row["revenue"]
        other = row["last_channel"] if within("last_channel_touch_at", days_30) else None
        direct = "DIRECT" if within("last_direct_touch_at", days_30) else "UNKNOWN"
        channels[row["order_id"]] = other or direct
    assert channels == {row["order_id"]: row["channel"] for row in order_rows()}
    for row in campaign_rows():
        key = (row["report_month"], row["campaign_code"])
        assert revenue.pop(key, Decimal(0)) == row["attributed_revenue"], key
    assert not revenue, "revenue of a campaign or a month that the report does not have"


def test_the_spend_times_the_rate_gives_the_report_again() -> None:
    rates = {row["rate_date"].strftime("%Y-%m"): row["rate"] for row in rate_rows()}
    spent: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for row in spend_rows():
        if row["campaign_status"] != "DRAFT":
            spent[row["spend_date"].strftime("%Y-%m"), row["campaign_code"]] += row["spend_usd"]
    for row in campaign_rows():
        month, code = row["report_month"], row["campaign_code"]
        assert row["spend"] == round(spent.pop((month, code), Decimal(0)) * rates[month], 2)
    assert not spent
