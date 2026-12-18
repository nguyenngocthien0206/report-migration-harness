"""Rows of MktDB."""

from __future__ import annotations

import datetime as dt
import random
from decimal import Decimal
from typing import Any

from estate.catalog import FIRST_DAY, LAST_DAY

type Row = dict[str, Any]

DIRECT = "DIRECT"
CAMPAIGNS = (
    ("Tết sum vầy", "SEARCH", "ENDED"),
    ("Chào xuân", "SOCIAL", "ENDED"),
    ("Tìm kiếm thương hiệu", "SEARCH", "ACTIVE"),
    ("Video ra mắt", "VIDEO", "ACTIVE"),
    ("Bản tin khách cũ", "EMAIL", "ACTIVE"),
    ("Đối tác giới thiệu", "AFFILIATE", "ACTIVE"),
    ("Hè rực rỡ", "SOCIAL", "ACTIVE"),
    ("Giảm giá giữa mùa", "SOCIAL", "PAUSED"),
    ("Tìm kiếm mở rộng", "SEARCH", "PAUSED"),
    ("Nháp mùa thu", "VIDEO", "DRAFT"),
)
DAYS = [FIRST_DAY + dt.timedelta(days=n) for n in range((LAST_DAY - FIRST_DAY).days + 1)]
# Minutes between the only touchpoint and the conversion: on a limit and one minute past it.
EDGES = (7 * 1440, 7 * 1440 + 1, 30 * 1440, 30 * 1440 + 1, 0)


def build(rng: random.Random, scale: int) -> dict[str, list[Row]]:
    """Build the tables of the marketing system."""
    campaigns = [
        {
            "CampaignID": number,
            "CampaignCode": f"CP{number:03d}",
            "CampaignName": f"{name} (mẫu)",
            "ChannelCode": channel,
            "StatusCode": status,
        }
        for number, (name, channel, status) in enumerate(CAMPAIGNS, start=1)
    ]
    touchpoints, conversions = _journeys(rng, campaigns, 420 * scale)
    return {
        "Campaign": campaigns,
        "AdSpendDaily": _spend(rng, campaigns),
        "Touchpoint": touchpoints,
        "Conversion": conversions,
        "FxRateDaily": _rates(rng),
    }


def _spend(rng: random.Random, campaigns: list[Row]) -> list[Row]:
    rows = []
    for day in DAYS:
        for campaign in campaigns:
            # Ended campaigns stopped in March, so they have no spend in June.
            if campaign["StatusCode"] == "ENDED" and day >= dt.date(2026, 4, 1):
                continue
            if campaign["ChannelCode"] == "EMAIL" or rng.random() < 0.1:
                continue
            clicks = rng.randint(20, 400)
            rows.append(
                {
                    "SpendDate": day,
                    "CampaignID": campaign["CampaignID"],
                    "SpendUSD": Decimal(clicks * rng.randint(8, 35)) / 100,
                    "Impressions": clicks * rng.randint(20, 90),
                    "Clicks": clicks,
                }
            )
    return rows


def _rates(rng: random.Random) -> list[Row]:
    rate = Decimal(25000)
    rows = []
    for day in DAYS:
        rows.append({"RateDate": day, "CurrencyCode": "USD", "RateVND": rate.quantize(Decimal(1))})
        rate += rng.randint(-40, 48)
    return rows


def _journeys(rng: random.Random, campaigns: list[Row], count: int) -> tuple[list[Row], list[Row]]:
    usable = [campaign for campaign in campaigns if campaign["StatusCode"] != "DRAFT"]
    touches: list[Row] = []
    conversions: list[Row] = []

    def touch(visitor: int, at: dt.datetime, campaign: Row | None) -> None:
        touches.append(
            {
                "VisitorID": visitor,
                "CampaignID": campaign["CampaignID"] if campaign else None,
                "ChannelCode": campaign["ChannelCode"] if campaign else DIRECT,
                "TouchedAt": at,
            }
        )

    for visitor in range(1, count + 1):
        edge = EDGES[visitor - 1] if visitor <= len(EDGES) else None
        day = dt.date(2026, 6, 15) if edge is not None else rng.choice(DAYS)
        at = dt.datetime.combine(day, dt.time(rng.randint(0, 23), rng.randint(0, 59)))
        if edge is not None:
            touch(visitor, at - dt.timedelta(minutes=edge), usable[2])
        else:
            for _ in range(rng.choices((0, 1, 2, 3, 4), weights=(4, 34, 32, 20, 10))[0]):
                before = at - dt.timedelta(minutes=int(rng.random() ** 2 * 45 * 1440))
                if before.date() >= FIRST_DAY:
                    touch(visitor, before, rng.choice(usable) if rng.random() < 0.68 else None)
        conversions.append(
            {
                "OrderID": f"WEB-{visitor:06d}",
                "VisitorID": visitor,
                "ConvertedAt": at,
                "RevenueVND": Decimal(rng.randint(150, 4500) * 1000),
            }
        )
    # The tracking tag fired twice: same order, some seconds later on the same day.
    for row in [row for row in conversions if row["ConvertedAt"].second == 0]:
        if rng.random() < 0.05:
            again = row["ConvertedAt"] + dt.timedelta(seconds=rng.randint(1, 50))
            conversions.append(row | {"ConvertedAt": again})
    # Visits that never led to an order.
    for visitor in range(count + 1, count + count // 4 + 1):
        at = dt.datetime.combine(rng.choice(DAYS), dt.time(rng.randint(0, 23), rng.randint(0, 59)))
        touch(visitor, at, rng.choice(usable))
    return (
        _numbered(touches, "TouchpointID", "TouchedAt"),
        _numbered(conversions, "ConversionID", "ConvertedAt"),
    )


def _numbered(rows: list[Row], key: str, time: str) -> list[Row]:
    ordered = sorted(rows, key=lambda row: (row[time], row["VisitorID"]))
    return [{key: number} | row for number, row in enumerate(ordered, start=1)]
