"""Right answers of MKT-001 and MKT-002, computed without SQL."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from estate.catalog import Case
from estate.data import Estate, Row
from estate.data_marketing import DIRECT
from estate.tables import Off, Table, money, ratio, view


def _touches(estate: Estate) -> dict[int, list[Row]]:
    found: dict[int, list[Row]] = defaultdict(list)
    for row in estate.rows("MktDB", "Touchpoint"):
        found[row["VisitorID"]].append(row)
    for rows in found.values():
        rows.sort(key=lambda row: (row["TouchedAt"], row["TouchpointID"]))
    return found


def _before(
    touches: list[Row], at: dt.datetime, days: int | None, keep: Callable[[Row], bool]
) -> list[Row]:
    first = at - dt.timedelta(days=days) if days is not None else dt.datetime.min
    return [row for row in touches if first <= row["TouchedAt"] <= at and keep(row)]


def spend_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.usp_ExportCampaignSpendRevenue`."""
    month = str(case.parameters["Month"])
    spend: dict[int, Decimal] = defaultdict(Decimal)
    for row in estate.rows("MktDB", "AdSpendDaily"):
        if row["SpendDate"].strftime("%Y-%m") == month:
            spend[row["CampaignID"]] += row["SpendUSD"]
    touches = _touches(estate)
    once: dict[str, Row] = {}
    for row in sorted(estate.rows("MktDB", "Conversion"), key=lambda row: row["ConversionID"]):
        once.setdefault(row["OrderID"], row)
    revenue: dict[int, Decimal] = defaultdict(Decimal)
    days = 30 if "last_touch_7_days" in off else 7
    for row in once.values():
        if row["ConvertedAt"].strftime("%Y-%m") != month:
            continue
        seen = _before(
            touches[row["VisitorID"]],
            row["ConvertedAt"],
            days,
            lambda touch: touch["CampaignID"] is not None,
        )
        if seen:
            revenue[seen[-1]["CampaignID"]] += row["RevenueVND"]
    hidden = {"DRAFT", "PAUSED"} if "paused" in off else {"DRAFT"}
    rows = [
        (
            month,
            row["CampaignCode"],
            row["CampaignName"],
            row["StatusCode"],
            money(spend[row["CampaignID"]]),
            money(revenue[row["CampaignID"]]),
        )
        for row in sorted(estate.rows("MktDB", "Campaign"), key=lambda row: row["CampaignCode"])
        if row["StatusCode"] not in hidden
    ]
    columns = ("SpendMonth", "CampaignCode", "CampaignName", "StatusCode", "SpendUSD", "RevenueVND")
    return Table(columns, tuple(rows))


def rates(estate: Estate) -> dict[str, Decimal]:
    """Return the rate of the first day of each month, as kept by hand in the workbook."""
    return {
        row["RateDate"].strftime("%Y-%m"): row["RateVND"]
        for row in estate.rows("MktDB", "FxRateDaily")
        if row["RateDate"].day == 1 and row["CurrencyCode"] == "USD"
    }


def spend_report(estate: Estate, case: Case, off: Off) -> Table:
    """The workbook converts USD with the rate of the first day of the month."""
    month = str(case.parameters["Month"])
    if "first_day_fx" in off:  # the average of the month
        daily = [
            row["RateVND"]
            for row in estate.rows("MktDB", "FxRateDaily")
            if row["RateDate"].strftime("%Y-%m") == month and row["CurrencyCode"] == "USD"
        ]
        rate = money(sum(daily, Decimal(0)) / len(daily), 4)
    else:
        rate = rates(estate)[month]
    result = spend_oracle(estate, case, off)
    rows = []
    for row in result.rows:
        cost = money(row[4] * rate)
        rows.append((*row, cost, ratio(row[5], cost)))
    return Table((*result.columns, "SpendVND", "ROAS"), tuple(rows))


def conversions_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.vw_ExportTouchpointConversions`."""
    touches = _touches(estate)
    days = None if "lookback_30_days" in off else 30
    rows: list[tuple[Any, ...]] = []
    for row in estate.rows("MktDB", "Conversion"):
        seen = _before(touches[row["VisitorID"]], row["ConvertedAt"], days, lambda touch: True)
        other = [touch for touch in seen if touch["ChannelCode"] != DIRECT]
        if "direct_only_if_sole" in off:
            other = seen
        channel = other[-1]["ChannelCode"] if other else DIRECT if seen else "UNKNOWN"
        rows.append((row["OrderID"], row["ConvertedAt"].date(), channel, row["RevenueVND"]))
    return view(("OrderID", "ConversionDate", "Channel", "RevenueVND"), rows, case)


def conversions_report(estate: Estate, case: Case, off: Off) -> Table:
    """The macro removes duplicates by order; the pivot adds up the channels."""
    seen: set[str] = set()
    channels: dict[str, list[Any]] = defaultdict(lambda: [0, Decimal(0)])
    for order, _, channel, revenue in conversions_oracle(estate, case, off).rows:
        if order in seen and "duplicates" not in off:
            continue
        seen.add(order)
        channels[channel][0] += 1
        channels[channel][1] += revenue
    rows = [(channel, *values) for channel, values in sorted(channels.items())]
    return Table(("Channel", "OrderCount", "RevenueVND"), tuple(rows))
