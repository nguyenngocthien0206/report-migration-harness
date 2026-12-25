"""What the marketing marts must hold, computed from the demo estate without SQL.

`tests/parity/test_verify_root_mkt00*.py` compares the relations that verify built with it, also
where parity has no case, and `test_control_figures_marketing.py` the figures that the business
signs. Keys are the column names of the relations. The legacy answers come from
`demo/estate/expected_marketing.py`; the two reports have rules of their own, so the touches of an
order are searched here a second time, however old they are.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from estate_support import UTC_PLUS_7, built

from estate.catalog import Case
from estate.data import Estate
from estate.expected_marketing import conversions_oracle, rates, spend_report

type Row = dict[str, Any]

MONTHS = ("2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06")
DIRECT = "DIRECT"
CAMPAIGN = (
    "report_month",
    "campaign_code",
    "campaign_name",
    "status",
    "spend_usd",
    "attributed_revenue",
    "spend",
    "roas",
)


def campaign_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.marketing.campaign_roas_monthly`: every campaign but drafts, in all six months.

    ROAS is null without spend, and 0 with spend that brought no order.
    """
    rows = []
    for month in MONTHS:
        answer = spend_report(estate or built(), Case("any", {"Month": month}), ())
        for values in answer.rows:
            row = dict(zip(CAMPAIGN, values, strict=True))
            assert row["report_month"] == month
            rows.append(row | {"roas": number(row["roas"])})
    return rows


def number(value: Any) -> Decimal | None:
    """A ratio of the workbook; the cell is empty when there is nothing to divide by."""
    return None if value in (None, "") else Decimal(str(value))


def order_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.marketing.order_channels`: one row per order, although the tag sent some twice."""
    found: dict[str, Row] = {}
    for order, day, channel, revenue in conversions_oracle(estate or built(), Case("all"), ()).rows:
        row = {"order_id": order, "conversion_date": day, "channel": channel, "revenue": revenue}
        assert found.setdefault(order, row) == row, f"the two messages of {order} differ"
    return [found[order] for order in sorted(found)]


def channel_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.marketing.channel_conversions_daily`: orders and revenue by day and channel."""
    days: dict[tuple[dt.date, str], list[Decimal]] = defaultdict(list)
    for row in order_rows(estate):
        days[row["conversion_date"], row["channel"]].append(row["revenue"])
    return [
        {
            "conversion_date": day,
            "channel": channel,
            "order_count": len(values),
            "revenue": sum(values, Decimal(0)),
            "report_month": day.strftime("%Y-%m"),
        }
        for (day, channel), values in sorted(days.items())
    ]


def touch_rows(estate: Estate | None = None) -> list[Row]:
    """`in.marketing.order_touches`: the last touches at or before an order, of any age, in UTC."""
    estate = estate or built()
    codes = {row["CampaignID"]: row["CampaignCode"] for row in estate.rows("MktDB", "Campaign")}
    visits: dict[int, list[Row]] = defaultdict(list)
    for row in estate.rows("MktDB", "Touchpoint"):
        visits[row["VisitorID"]].append(row)
    orders: dict[str, Row] = {}
    for row in sorted(estate.rows("MktDB", "Conversion"), key=lambda row: row["ConversionID"]):
        orders.setdefault(row["OrderID"], row)
    rows = []
    for order, row in sorted(orders.items()):
        seen = [
            visit for visit in visits[row["VisitorID"]] if visit["TouchedAt"] <= row["ConvertedAt"]
        ]
        campaign = last([visit for visit in seen if visit["CampaignID"] is not None])
        channel = last([visit for visit in seen if visit["ChannelCode"] != DIRECT])
        direct = last([visit for visit in seen if visit["ChannelCode"] == DIRECT])
        rows.append(
            {
                "order_id": order,
                "converted_at": row["ConvertedAt"] - UTC_PLUS_7,
                "conversion_date": row["ConvertedAt"].date(),
                "revenue": row["RevenueVND"],
                "last_campaign_code": campaign and codes[campaign["CampaignID"]],
                "last_campaign_touch_at": campaign and campaign["TouchedAt"] - UTC_PLUS_7,
                "last_channel": channel and channel["ChannelCode"],
                "last_channel_touch_at": channel and channel["TouchedAt"] - UTC_PLUS_7,
                "last_direct_touch_at": direct and direct["TouchedAt"] - UTC_PLUS_7,
            }
        )
    return rows


def last(visits: list[Row]) -> Row | None:
    """The latest visit; of two at the same moment the one with the higher number."""
    return max(visits, key=lambda row: (row["TouchedAt"], row["TouchpointID"]), default=None)


def spend_rows(estate: Estate | None = None) -> list[Row]:
    """`in.marketing.campaign_spend`: every day of spend, that of the draft campaign as well."""
    estate = estate or built()
    campaigns = {row["CampaignID"]: row for row in estate.rows("MktDB", "Campaign")}
    return [
        {
            "spend_date": row["SpendDate"],
            "campaign_code": campaigns[row["CampaignID"]]["CampaignCode"],
            "campaign_status": campaigns[row["CampaignID"]]["StatusCode"],
            "spend_usd": row["SpendUSD"],
            "impressions": row["Impressions"],
            "clicks": row["Clicks"],
        }
        for row in estate.rows("MktDB", "AdSpendDaily")
    ]


def rate_rows(estate: Estate | None = None) -> list[Row]:
    """`in.marketing.fx_rates`: the sheet `Ty gia` in the form of the pack."""
    return [
        {
            "rate_date": dt.date.fromisoformat(f"{month}-01"),
            "from_currency": "USD",
            "to_currency": "VND",
            "rate_type": "FIRST_DAY",
            "rate": rate,
        }
        for month, rate in sorted(rates(estate or built()).items())
    ]
