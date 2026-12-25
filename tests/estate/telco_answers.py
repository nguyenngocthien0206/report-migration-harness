"""What the telco marts must hold, computed from the demo estate without SQL.

`tests/parity/test_verify_root_tel00*.py` compares the marts that verify built with it, also where
parity has no case, and `test_control_figures_telco.py` the figures that the business signs. Keys
are the column names of the marts. `demo/estate/expected_telco.py` has the legacy answers.
"""

from __future__ import annotations

import calendar
import csv
import datetime as dt
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from estate_support import UTC_PLUS_7, built

from estate.catalog import FIRST_DAY, LAST_DAY, Case
from estate.data import Estate
from estate.data_telco import TEST_PREFIXES, subscriber_daily
from estate.expected_telco import CHURN_DAYS, churn_oracle, recharge_oracle
from estate.tables import money

type Row = dict[str, Any]


def read_csv(path: Path) -> list[dict[str, str]]:
    """The rows of a golden file."""
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def month_ends(first: dt.date = FIRST_DAY, last: dt.date = LAST_DAY) -> list[dt.date]:
    """The last days of the months of a range."""
    found = []
    year, month = first.year, first.month
    while (end := dt.date(year, month, calendar.monthrange(year, month)[1])) <= last:
        found.append(end)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return found


def nearest(value: Fraction, places: int) -> Decimal:
    """Round an exact number half away from zero. No value here is negative."""
    assert value >= 0
    return Decimal(int(value * 10**places + Fraction(1, 2))).scaleb(-places)


def arpu_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.telco.arpu_monthly`: every month and prefix, without the test SIMs."""
    estate = estate or built()
    prefix = {row["SubscriberID"]: row["Msisdn"][:6] for row in estate.rows("BssDB", "Subscriber")}
    charges: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    for row in estate.rows("BssDB", "UsageDaily"):
        if (code := prefix[row["SubscriberID"]]) not in TEST_PREFIXES:
            charges[row["UsageDate"].strftime("%Y-%m"), code].append(row["ChargeVND"])
    rows = []
    for (month, code), values in sorted(charges.items()):
        days = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
        revenue = sum(values, Decimal(0))
        rows.append(
            {
                "report_month": month,
                "msisdn_prefix": code,
                "revenue": revenue,
                "revenue_thousand_vnd": revenue / 1000,
                "active_subscriber_days": len(values),
                "average_daily_active_subscribers": nearest(Fraction(len(values), days), 4),
                "arpu": nearest(Fraction(revenue) * days / len(values), 2),
            }
        )
    return rows


def churn_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.telco.churn_monthly`: every month that the daily status covers to its last day."""
    names = ("opening_active_subscribers", "churned_subscribers", "churn_rate")
    rows = []
    for end in month_ends():
        answer = churn_oracle(estate or built(), Case("any", {"MonthEnd": end}), ())
        rows += [
            {
                "month_end_date": day,
                "subscription_type": kind,
                **dict(zip(names, values, strict=True)),
                "report_month": end.strftime("%Y-%m"),
            }
            for day, kind, *values in answer.rows
        ]
    return rows


def status_months(estate: Estate | None = None) -> list[Row]:
    """`in.telco.subscriber_months`: every subscriber activated by the end of a month.

    Active at the end of a day: not ported out, and a recharge less than 90 days ago.
    """
    tables = (estate or built()).tables["BssDB"]

    def status(day: dt.date) -> dict[int, tuple[Row, bool]]:
        found = {}
        for row in subscriber_daily(tables, [day]):
            last = row["LastRechargeDate"]
            fresh = last is not None and (day - last).days < CHURN_DAYS
            found[row["SubscriberID"]] = (row, bool(row["IsActive"]) and fresh)
        return found

    rows = []
    for end in month_ends():
        start = end.replace(day=1)
        before, first = (status(day) for day in (start - dt.timedelta(days=1), start))
        for number, (row, active) in status(end).items():
            rows.append(
                {
                    "month_start_date": start,
                    "subscriber_id": number,
                    "subscription_type": row["SubscriptionType"],
                    "is_active_at_previous_end": number in before and before[number][1],
                    "is_active_at_start": number in first and first[number][1],
                    "is_active_at_end": active,
                    "churn_reason": row["ChurnReason"],
                }
            )
    return rows


def recharge_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.telco.recharge_hourly`: every hour with a recharge, before 2026 as well."""
    rows = []
    for hour, channel, count, amount in recharge_oracle(estate or built(), Case("all"), ()).rows:
        day = (hour + UTC_PLUS_7).date()
        rows.append(
            {
                "recharge_hour_at": hour,
                "channel": channel,
                "recharge_date": day,
                "recharge_count": count,
                "recharge_amount": money(amount),
                "report_month": day.strftime("%Y-%m"),
            }
        )
    return rows
