"""Helpers shared by the tests of the demo estate (`legacy-estate`).

This is a module and not a `conftest.py`, because mypy refuses two modules with that name.
The expectations come from `demo/README.md` and SPEC 15.5, not from the code under test.
"""

from __future__ import annotations

import datetime as dt
import functools
import re
from collections.abc import Iterable, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from estate.catalog import EXCEL_PLACES, REPORTS
from estate.data import Estate, build
from estate.expected import report

type Row = dict[str, Any]

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "demo" / "README.md"
SQL_SERVER = ROOT / "inventory" / "sources" / "sqlserver"
WORKBOOKS = ROOT / "inventory" / "sources" / "workbooks"
SNAPSHOTS = ROOT / "inventory" / "sources" / "snapshots"
USAGE = ROOT / "inventory" / "usage"
GOLDEN = ROOT / "tests" / "golden" / "legacy"

ALL_CASES = [(report_id, case.name) for report_id, r in REPORTS.items() for case in r.cases]
ALL_QUIRKS = [(report_id, quirk.id) for report_id, r in REPORTS.items() for quirk in r.quirks]
EXCEL_QUIRKS = [
    (report_id, quirk.id)
    for report_id, r in REPORTS.items()
    for quirk in r.quirks
    if quirk.place in EXCEL_PLACES
]
DATABASE_QUIRKS = [quirk for quirk in ALL_QUIRKS if quirk not in EXCEL_QUIRKS]

UTC_PLUS_7 = dt.timedelta(hours=7)


@functools.cache
def built() -> Estate:
    """The estate at scale 1, built once. Tests must not change it."""
    return build(scale=1)


def days(first: dt.date, last: dt.date) -> list[dt.date]:
    """All days of a range, both ends included."""
    return [first + dt.timedelta(days=n) for n in range((last - first).days + 1)]


# --- the README as a data dictionary ------------------------------------------------------------


def _sections() -> dict[str, str]:
    parts = re.split(r"^## (.+)$", README.read_text(encoding="utf-8"), flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def _rows(section: str) -> list[list[str]]:
    lines = [line for line in section.splitlines() if line.startswith("| ")]
    return [[cell.strip() for cell in line.strip("|").split(" | ")] for line in lines]


@functools.cache
def readme_tables() -> dict[tuple[str, str], list[tuple[str, str, bool]]]:
    """Columns of every documented table: name, SQL type and whether null is allowed."""
    found = {}
    for database in ("SalesDB", "BssDB", "MktDB"):
        for cells in _rows(_sections()[database]):
            columns = re.findall(r"`(\w+) ([a-z]\w*(?:\([\d,]+\))?)( null)?`", cells[1])
            if columns and len(cells) == 2:
                found[database, cells[0].strip("`")] = [
                    (n, t, bool(null)) for n, t, null in columns
                ]
    assert len(found) == 18, sorted(found)
    return found


@functools.cache
def readme_results() -> dict[str, list[str]]:
    """Result column names of every report."""
    found = {}
    for database in ("SalesDB", "BssDB", "MktDB"):
        for cells in _rows(_sections()[database]):
            if cells[0] in REPORTS:
                # Remarks in parentheses also use backticks: `StoreStatus varchar(6)` (`OPEN`, ...).
                plain = re.sub(r" \(`[^)]*\)", "", cells[2])
                found[cells[0]] = re.findall(r"`(\w+)[^`]*`", plain)
    assert set(found) == set(REPORTS)
    return found


@functools.cache
def readme_extra_objects() -> set[str]:
    """Objects without a report, as `database.dbo.name`."""
    cells = _rows(_sections()["Objects without a report"])
    return {found[0] for row in cells if (found := re.findall(r"`(\w+\.dbo\.\w+)", row[0]))}


# --- comparing text and spreadsheet cells with typed values -------------------------------------


def same(shown: object, value: object) -> bool:
    """Compare a CSV field, a text from SQL Server or a spreadsheet cell with a typed value."""
    if value is None:
        return shown in (None, "", "NULL")
    if shown is None:
        return False
    try:
        if isinstance(value, int | Decimal):
            number = Decimal(int(shown) if isinstance(shown, bool) else str(shown))
            # Excel keeps 15 to 17 digits, so a float is never exact.
            slack = max(Decimal("0.000001"), abs(Decimal(value)) * Decimal("1e-12"))
            return abs(number - value) <= slack if isinstance(shown, float) else number == value
        if isinstance(value, dt.datetime):
            return dt.datetime.fromisoformat(str(shown)) == value
        if isinstance(value, dt.date):
            moment = dt.datetime.fromisoformat(str(shown))
            return moment == dt.datetime.combine(value, dt.time())
    except (InvalidOperation, ValueError):
        return False
    return str(shown) == str(value)


def differences(
    shown: Sequence[Sequence[object]], expected: Sequence[Sequence[object]]
) -> list[str]:
    """First differing rows of two results, in order. Empty when they are the same."""
    if len(shown) != len(expected):
        return [f"{len(shown)} rows instead of {len(expected)}"]
    return [
        f"row {number}: {list(left)} instead of {list(right)}"
        for number, (left, right) in enumerate(zip(shown, expected, strict=True), 1)
        if len(left) != len(right) or not all(map(same, left, right))
    ][:5]


# --- rows of small estates ----------------------------------------------------------------------


def moment(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text)


def day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def daily_rows(
    subscribers: Iterable[Row], recharges: Iterable[Row], port_outs: Iterable[Row], on: dt.date
) -> list[Row]:
    """`SubscriberDaily` of one day by the rule of the README, written apart from the estate."""
    last: dict[int, dt.date] = {}
    for recharge in recharges:
        local_day = (recharge["RechargedAtUtc"] + UTC_PLUS_7).date()
        if local_day <= on:
            known = last.get(recharge["SubscriberID"], local_day)
            last[recharge["SubscriberID"]] = max(known, local_day)
    gone = {row["SubscriberID"] for row in port_outs if row["PortOutDate"] <= on}
    return [
        {
            "SnapshotDate": on,
            "SubscriberID": row["SubscriberID"],
            "SubscriptionType": row["SubscriptionType"],
            "IsActive": 0 if row["SubscriberID"] in gone else 1,
            "LastRechargeDate": last.get(row["SubscriberID"]),
            "ChurnReason": "PORT_OUT" if row["SubscriberID"] in gone else None,
        }
        for row in subscribers
        if row["ActivationDate"] <= on
    ]


@functools.cache
def sim_prefixes() -> tuple[list[str], list[str]]:
    """Normal prefixes and hidden test SIM prefixes, found by what TEL-001 shows of each.

    The list of hidden prefixes is data of the estate. A small estate needs one of each kind.
    """
    prefixes = sorted({row["Msisdn"][:6] for row in built().rows("BssDB", "Subscriber")})
    shown = [prefix for prefix in prefixes if report(one_sim(prefix), "TEL-001", "h1_2026").rows]
    hidden = [prefix for prefix in prefixes if prefix not in shown]
    assert shown, "every SIM prefix is hidden"
    assert hidden, "no SIM prefix is hidden"
    return shown, hidden


def one_sim(prefix: str) -> Estate:
    """An estate with one subscriber who was active on one day."""
    return Estate(
        tables={
            "BssDB": {
                "Subscriber": [subscriber(1, prefix=prefix)],
                "UsageDaily": [usage(1, "2026-01-01", "1000")],
            }
        }
    )


def subscriber(
    number: int, prefix: str = "840000", kind: str = "PREPAID", activated: str = "2025-01-01"
) -> Row:
    return {
        "SubscriberID": number,
        "Msisdn": f"{prefix}{number:05}",
        "SubscriptionType": kind,
        "ActivationDate": day(activated),
    }


def usage(subscriber_id: int, on: str, charge: str) -> Row:
    return {
        "UsageDate": day(on),
        "SubscriberID": subscriber_id,
        "VoiceMinutes": 1,
        "DataMB": 1,
        "ChargeVND": Decimal(charge),
    }
