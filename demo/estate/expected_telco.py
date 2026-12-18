"""Right answers of TEL-001 to TEL-003, computed without SQL."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from estate.catalog import Case
from estate.data import Estate, Row
from estate.data_telco import TEST_PREFIXES, UTC7, subscriber_daily
from estate.tables import Off, Table, money, ratio, sort_key, view

CHURN_DAYS = 90


def arpu_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.vw_ExportArpu`."""
    prefix = {row["SubscriberID"]: row["Msisdn"][:6] for row in estate.rows("BssDB", "Subscriber")}
    revenue: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    active: dict[tuple[str, str], list[int]] = defaultdict(list)
    for row in estate.rows("BssDB", "UsageDaily"):
        key = (row["UsageDate"].strftime("%Y-%m"), prefix[row["SubscriberID"]])
        revenue[key] += row["ChargeVND"]
        active[key].append(row["SubscriberID"])
    rows = []
    for (month, code), total in revenue.items():
        days = calendar.monthrange(int(month[:4]), int(month[5:]))[1]
        users = active[month, code]
        average = (
            Decimal(len(set(users)))  # everybody seen in the month
            if "daily_actives" in off
            else Decimal(len(users)) / days
        )
        rows.append((month, code, money(total), money(average, 4)))
    columns = ("ReportMonth", "MsisdnPrefix", "RevenueVND", "AvgDailyActives")
    return view(columns, rows, case)


def arpu_report(estate: Estate, case: Case, off: Off) -> Table:
    """The pivot hides test SIMs and divides the sums of a month."""
    months: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for month, prefix, revenue, actives in arpu_oracle(estate, case, off).rows:
        if prefix in TEST_PREFIXES and "test_sims" not in off:
            continue
        months[month][0] += revenue if "thousand_vnd" in off else revenue / 1000
        months[month][1] += actives
    rows = [
        (month, revenue, actives, ratio(revenue, actives))
        for month, (revenue, actives) in sorted(months.items())
    ]
    return Table(("ReportMonth", "RevenueKVND", "AvgDailyActives", "ARPU"), tuple(rows))


def _days(estate: Estate, date: dt.date, off: Off) -> dict[int, Row]:
    rows = estate.rows("BssDB", "SubscriberDaily")
    if "port_outs" in off or not rows:
        rows = subscriber_daily(estate.tables.get("BssDB", {}), [date], "port_outs" not in off)
    return {row["SubscriberID"]: row for row in rows if row["SnapshotDate"] == date}


def churn_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.usp_ExportChurn`."""
    end: Any = case.parameters["MonthEnd"]
    start = end.replace(day=1)
    limit = 60 if "no_recharge_90_days" in off else CHURN_DAYS
    at_start, at_end = _days(estate, start, off), _days(estate, end, off)

    def silent(row: Row, date: dt.date) -> bool:
        last = row["LastRechargeDate"]
        return last is None or (date - last).days >= limit

    base: dict[str, int] = defaultdict(int)
    churned: dict[str, int] = defaultdict(int)
    actives: dict[str, int] = defaultdict(int)
    for number, row in at_start.items():
        counts = row["IsActive"] and not silent(row, start)
        base[row["SubscriptionType"]] += counts  # a type without any base keeps its row
        if not counts:
            continue
        final = at_end.get(number)
        if final and (final["ChurnReason"] is not None or silent(final, end)):
            churned[row["SubscriptionType"]] += 1
    for row in at_end.values():
        if row["IsActive"] and not silent(row, end):
            actives[row["SubscriptionType"]] += 1
    if "active_at_start" in off:  # divides by the actives at the end
        base = actives
    rows = [
        (end, kind, count, churned[kind], ratio(churned[kind], count))
        for kind, count in sorted(base.items())
    ]
    columns = ("MonthEnd", "SubscriptionType", "ActiveAtStart", "ChurnedCount", "ChurnRate")
    return Table(columns, tuple(rows))


def recharge_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.vw_ExportRechargeDaily`."""
    names = {
        row["SourceCode"]: row["ChannelName"] for row in estate.rows("BssDB", "RechargeChannel")
    }
    sums: dict[tuple[dt.datetime, str], list[Decimal]] = defaultdict(list)
    for row in estate.rows("BssDB", "Recharge"):
        channel = names.get(row["SourceCode"])
        if channel is None:
            channel = row["SourceCode"] if "other_channel" in off else "OTHER"
        hour = row["RechargedAtUtc"].replace(minute=0, second=0, microsecond=0)
        sums[hour, channel].append(row["AmountVND"])
    columns = ("RechargeHourUtc", "Channel", "RechargeCount", "AmountVND")
    rows = [(*key, len(values), money(sum(values, Decimal(0)))) for key, values in sums.items()]
    return view(columns, rows, case)


def recharge_report(estate: Estate, case: Case, off: Off) -> Table:
    """Power Query moves the hours to UTC+7 and groups them by day."""
    days: dict[tuple[dt.date, str], list[Any]] = defaultdict(lambda: [0, Decimal(0)])
    for hour, channel, count, amount in recharge_oracle(estate, case, off).rows:
        local = hour if "local_day" in off else hour + UTC7
        days[local.date(), channel][0] += count
        days[local.date(), channel][1] += amount
    rows = sorted(((*key, *values) for key, values in days.items()), key=sort_key)
    return Table(("RechargeDate", "Channel", "RechargeCount", "AmountVND"), tuple(rows))
