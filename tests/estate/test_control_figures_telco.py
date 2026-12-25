"""The control figures of the telco migrations are the numbers of the demo estate (SPEC 25.3).

Solved when (`telco-pack`): "TEL-001, TEL-002 and TEL-003 with ... control figures". A figure is an
oracle: it comes from the business and never from a mart. Here the business is synthetic, so its
numbers are computed a second time in Python from the source rows (`telco_answers.py`). A wrong
figure would make a right mart fail L4, or the owner sign a wrong number.

March and April have no parity case of their own month (TEL-001, TEL-003) or none at all (TEL-002).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from control_figure_checks import Close, FigureChecks
from estate_support import GOLDEN
from telco_answers import arpu_rows, churn_rows, read_csv, recharge_rows

CLOSES = {
    close.file: close
    for close in (
        Close(
            "revenue_close/2026-03.yaml",
            "TEL-001",
            arpu_rows,
            frozenset({"report_month", "msisdn_prefix"}),
            {"revenue": "VND"},
        ),
        Close(
            "churn_report/2026-04.yaml",
            "TEL-002",
            churn_rows,
            frozenset({"report_month", "month_end_date", "subscription_type"}),
            {"opening_active_subscribers": None, "churned_subscribers": None},
        ),
        Close(
            "recharge_close/2026-03.yaml",
            "TEL-003",
            recharge_rows,
            frozenset({"report_month", "recharge_date", "channel"}),
            {"recharge_amount": "VND"},
        ),
    )
}


class TestTelcoFigures(FigureChecks):
    """The closes of March and April 2026."""

    closes = CLOSES


def test_the_second_computation_equals_the_legacy_answers() -> None:
    """The helper itself, against the golden answers of the legacy objects."""
    arpu = {(row["report_month"], row["msisdn_prefix"]): row for row in arpu_rows()}
    golden = [
        row
        for row in read_csv(GOLDEN / "TEL-001" / "h1_2026.oracle.csv")
        if row["MsisdnPrefix"] not in ("840098", "840099")
    ]
    assert len(arpu) == len(golden) == 18
    for row in golden:
        mine = arpu[row["ReportMonth"], row["MsisdnPrefix"]]
        assert mine["revenue"] == Decimal(row["RevenueVND"])
        assert mine["average_daily_active_subscribers"] == Decimal(row["AvgDailyActives"])
    churn = {(str(row["month_end_date"]), row["subscription_type"]): row for row in churn_rows()}
    assert len(churn) == 12, "two types in six months"
    for case in ("feb_2026", "jun_2026"):
        for row in read_csv(GOLDEN / "TEL-002" / f"{case}.oracle.csv"):
            mine = churn[row["MonthEnd"], row["SubscriptionType"]]
            assert mine["opening_active_subscribers"] == int(row["ActiveAtStart"])
            assert mine["churned_subscribers"] == int(row["ChurnedCount"])
            assert mine["churn_rate"] == Decimal(row["ChurnRate"])
    days: dict[tuple[str, str], list[Any]] = {}
    for row in recharge_rows():
        found = days.setdefault((str(row["recharge_date"]), row["channel"]), [0, Decimal(0)])
        found[0] += row["recharge_count"]
        found[1] += row["recharge_amount"]
    for row in read_csv(GOLDEN / "TEL-003" / "h1_2026.report.csv"):
        assert days.pop((row["RechargeDate"], row["Channel"])) == [
            int(row["RechargeCount"]),
            Decimal(row["AmountVND"]),
        ]
    assert days, "recharges of 2025, outside every parity case"
    assert {day[:4] for day, _ in days} == {"2025"}
