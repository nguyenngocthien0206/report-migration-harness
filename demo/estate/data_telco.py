"""Rows of BssDB."""

from __future__ import annotations

import datetime as dt
import random
from bisect import bisect_right
from collections import defaultdict
from decimal import Decimal
from typing import Any

from estate.catalog import FIRST_DAY, LAST_DAY

type Row = dict[str, Any]

PREFIXES = ("840010", "840011", "840020")
# Known only to the analyst, who keeps them on a sheet of the workbook.
TEST_PREFIXES = ("840098", "840099")
CHANNELS = {"USSD": "USSD", "APP": "MOBILE_APP", "CARD": "SCRATCH_CARD", "BANK": "BANKING"}
UNMAPPED = ("KIOSK9", "GW-TEST")
UTC7 = dt.timedelta(hours=7)
FIRST_RECHARGE = dt.datetime(2025, 10, 1)
DAYS = [FIRST_DAY + dt.timedelta(days=n) for n in range((LAST_DAY - FIRST_DAY).days + 1)]
# Last recharges around the 90-day limit at the end of June, in UTC. The second one is already
# 2 April in UTC+7, so it is 89 days old there.
EDGE_RECHARGES = (dt.datetime(2026, 4, 1, 3), dt.datetime(2026, 4, 1, 17, 30))


def build(rng: random.Random, scale: int) -> dict[str, list[Row]]:
    """Build the tables of the billing system."""
    subscribers = _subscribers(rng, 300 * scale)
    port_outs = _port_outs(rng, subscribers)
    left = {row["SubscriberID"]: row["PortOutDate"] for row in port_outs}
    recharges = _recharges(rng, subscribers, left)
    tables = {
        "Subscriber": subscribers,
        "UsageDaily": _usage(rng, subscribers, left),
        "Recharge": recharges,
        "RechargeChannel": [
            {"SourceCode": code, "ChannelName": name} for code, name in CHANNELS.items()
        ],
        "PortOut": port_outs,
    }
    nights = [FIRST_DAY - dt.timedelta(days=1), *DAYS]
    return tables | {"SubscriberDaily": subscriber_daily(tables, nights)}


def subscriber_daily(
    tables: dict[str, list[Row]], dates: list[dt.date], port_outs: bool = True
) -> list[Row]:
    """Do what `dbo.usp_LoadSubscriberDaily` does for each date."""
    recharged: dict[int, list[dt.date]] = defaultdict(list)
    for row in tables.get("Recharge", []):
        recharged[row["SubscriberID"]].append((row["RechargedAtUtc"] + UTC7).date())
    for days in recharged.values():
        days.sort()
    left: dict[int, dt.date] = {}
    for row in tables.get("PortOut", []) if port_outs else []:
        date: dt.date = row["PortOutDate"]
        left[row["SubscriberID"]] = min(left.get(row["SubscriberID"], date), date)
    rows = []
    for night in dates:
        for subscriber in tables.get("Subscriber", []):
            if subscriber["ActivationDate"] > night:
                continue
            number = subscriber["SubscriberID"]
            days = recharged.get(number, [])
            position = bisect_right(days, night)
            gone = number in left and left[number] <= night
            rows.append(
                {
                    "SnapshotDate": night,
                    "SubscriberID": number,
                    "SubscriptionType": subscriber["SubscriptionType"],
                    "IsActive": not gone,
                    "LastRechargeDate": days[position - 1] if position else None,
                    "ChurnReason": "PORT_OUT" if gone else None,
                }
            )
    return rows


def _subscribers(rng: random.Random, count: int) -> list[Row]:
    rows = []
    for number in range(1, count + 1):
        prefix = rng.choice(TEST_PREFIXES) if number % 20 == 0 else rng.choice(PREFIXES)
        activated = dt.date(2024, 1, 1) + dt.timedelta(days=rng.randint(0, 600))
        if number % 10 == 3:
            activated = FIRST_DAY + dt.timedelta(days=rng.randint(0, 150))
        rows.append(
            {
                "SubscriberID": number,
                "Msisdn": f"{prefix}{number:05d}",
                "SubscriptionType": "POSTPAID" if number % 4 == 0 else "PREPAID",
                "ActivationDate": activated,
            }
        )
    return rows


def _port_outs(rng: random.Random, subscribers: list[Row]) -> list[Row]:
    rows: list[Row] = []
    for subscriber in subscribers:
        number = subscriber["SubscriberID"]
        if number % 12 != 5:
            continue
        date = FIRST_DAY + dt.timedelta(days=rng.randint(0, 180))
        rows.append(
            {
                "PortOutID": len(rows) + 1,
                "SubscriberID": number,
                "PortOutDate": max(date, subscriber["ActivationDate"] + dt.timedelta(days=1)),
            }
        )
    # One on each edge of the two months that have golden answers.
    for row, date in zip(
        rows,
        (dt.date(2026, 6, 1), LAST_DAY, dt.date(2026, 2, 1), dt.date(2026, 2, 28)),
        strict=False,
    ):
        row["PortOutDate"] = date
    return rows


def _recharges(rng: random.Random, subscribers: list[Row], left: dict[int, dt.date]) -> list[Row]:
    found: list[tuple[dt.datetime, int]] = []
    last = dt.datetime.combine(LAST_DAY, dt.time(16, 59))
    for subscriber in subscribers:
        number = subscriber["SubscriberID"]
        stop = last
        if number in left:
            stop = dt.datetime.combine(left[number], dt.time()) - UTC7
        if number % 9 == 1:  # stops paying one day, and churns 90 days later
            stop = min(stop, FIRST_RECHARGE + dt.timedelta(days=rng.randint(20, 220)))
        edge = EDGE_RECHARGES[number - 1] if number <= len(EDGE_RECHARGES) else None
        if edge:
            stop = edge - dt.timedelta(minutes=1)
        at = max(FIRST_RECHARGE, dt.datetime.combine(subscriber["ActivationDate"], dt.time()))
        while True:
            at += dt.timedelta(minutes=rng.randint(60 * 24 * 3, 60 * 24 * 32))
            if at > stop:
                break
            found.append((at.replace(second=rng.randint(0, 59)), number))
        if edge:
            found.append((edge, number))
    # Both sides of midnight UTC+7, in the hour that decides the day.
    for at in (dt.datetime(2026, 5, 31, 16, 59, 59), dt.datetime(2026, 5, 31, 17)):
        found.append((at, 4))
    rows = []
    for position, (at, number) in enumerate(sorted(found), start=1):
        codes = (*CHANNELS, *UNMAPPED)
        rows.append(
            {
                "RechargeID": position,
                "SubscriberID": number,
                "RechargedAtUtc": at,
                "AmountVND": Decimal(rng.choice((10, 20, 50, 100, 200, 500)) * 1000),
                "SourceCode": rng.choices(codes, weights=(30, 30, 15, 17, 5, 3))[0],
            }
        )
    return rows


def _usage(rng: random.Random, subscribers: list[Row], left: dict[int, dt.date]) -> list[Row]:
    rows = []
    for subscriber in subscribers:
        number = subscriber["SubscriberID"]
        test = subscriber["Msisdn"].startswith(TEST_PREFIXES)
        habit = 0.95 if test else rng.uniform(0.4, 0.95)
        for day in DAYS:
            if day < subscriber["ActivationDate"] or (number in left and day >= left[number]):
                continue
            if rng.random() >= habit:
                continue
            rows.append(
                {
                    "UsageDate": day,
                    "SubscriberID": number,
                    "VoiceMinutes": rng.randint(0, 45),
                    "DataMB": rng.randint(0, 3000),
                    "ChargeVND": Decimal(rng.randint(5, 80) * (9 if test else 1) * 100),
                }
            )
    return sorted(rows, key=lambda row: (row["UsageDate"], row["SubscriberID"]))
