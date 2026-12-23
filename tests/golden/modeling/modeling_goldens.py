"""Computes the goldens of `modeling-patterns` from the demo estate, without the harness or SQL.

    uv run python tests/golden/modeling/modeling_goldens.py --update-golden

writes both CSV files again. Without the flag it only says whether they are up to date. The estate
has a fixed seed, so the same code always gives the same bytes. Say in `PROGRESS.md` why a golden
changed.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import sys
from collections.abc import Sequence
from decimal import Decimal
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from estate.data import Estate

FOLDER = Path(__file__).resolve().parent

type Row = dict[str, Any]

TEL002 = FOLDER / "tel002_subscriber_status_history.csv"
RET003 = FOLDER / "ret003_inventory_snapshot.csv"
UTC_PLUS_7 = dt.timezone(dt.timedelta(hours=7))

# --- TEL-002: subscriber status history -----------------------------------------------------------

# The day before the first port-out of June, and the four days on which the estate puts a port-out
# at the edge of a month.
LOAD_DATES = (
    dt.date(2026, 1, 31),
    dt.date(2026, 2, 1),
    dt.date(2026, 2, 28),
    dt.date(2026, 5, 31),
    dt.date(2026, 6, 1),
    dt.date(2026, 6, 30),
)


def end_of_day(day: dt.date) -> dt.datetime:
    """The last second of a local day, UTC+7."""
    return dt.datetime.combine(day, dt.time(23, 59, 59), UTC_PLUS_7)


def in_utc(day: dt.date) -> dt.datetime:
    """The run time of a load as the history holds it: UTC, without a zone."""
    return end_of_day(day).astimezone(dt.UTC).replace(tzinfo=None)


def tel002_rows(estate: Estate) -> list[Row]:
    """One row per subscriber and unbroken stretch of loads that saw the same status."""
    left: dict[int, dt.date] = {}
    for row in estate.rows("BssDB", "PortOut"):
        day: dt.date = row["PortOutDate"]
        left[row["SubscriberID"]] = min(day, left.get(row["SubscriberID"], day))
    found = []
    for subscriber in sorted(estate.rows("BssDB", "Subscriber"), key=lambda r: r["SubscriberID"]):
        number = subscriber["SubscriberID"]
        loads = [day for day in LOAD_DATES if subscriber["ActivationDate"] <= day]
        gone_on = left.get(number, dt.date.max)
        seen = [(gone_on <= day, day) for day in loads]
        stretches = [
            (gone, [day for _, day in days]) for gone, days in groupby(seen, itemgetter(0))
        ]
        for position, (gone, days) in enumerate(stretches):
            following = stretches[position + 1][1][0] if position + 1 < len(stretches) else None
            found.append(
                {
                    "subscriber_id": number,
                    "subscription_type": subscriber["SubscriptionType"],
                    "activation_date": subscriber["ActivationDate"],
                    "is_active": not gone,
                    "churn_reason": "PORT_OUT" if gone else None,
                    "valid_from": in_utc(days[0]),
                    "valid_to": in_utc(following) if following else None,
                    "is_current": following is None,
                }
            )
    return found


# --- RET-003: monthly inventory snapshot ----------------------------------------------------------

# All stores would be more than 2,000 rows. Store 3 closes in February, store 6 in May, and store 9
# stays open, so the golden still shows entities that leave the snapshot.
GOLDEN_STORES = (3, 6, 9)


def ret003_rows(estate: Estate, stores: Sequence[int] | None = GOLDEN_STORES) -> list[Row]:
    """Month-end stock and its value by store and product. `None` takes every store."""
    found = [
        {
            "snapshot_month_date": row["SnapshotDate"].replace(day=1),
            "store_id": row["StoreID"],
            "product_id": row["ProductID"],
            "quantity_on_hand": row["QuantityOnHand"],
            "unit_cost_vnd": row["UnitCostVND"],
            "stock_value_vnd": row["UnitCostVND"] * row["QuantityOnHand"],
        }
        for row in estate.rows("SalesDB", "InventorySnapshot")
        if stores is None or row["StoreID"] in stores
    ]
    return sorted(found, key=lambda r: (r["snapshot_month_date"], r["store_id"], r["product_id"]))


# --- text -----------------------------------------------------------------------------------------


def shown(value: object) -> str:
    """One value as golden text: ISO dates and times, `true` or `false`, nothing for null."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, dt.date):  # a timestamp too
        return value.isoformat()
    return str(value)


def csv_text(rows: Sequence[Row]) -> str:
    """The rows as CSV, in the order given."""
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(rows[0])
    writer.writerows([shown(value) for value in row.values()] for row in rows)
    return stream.getvalue()


def goldens(estate: Estate) -> dict[Path, str]:
    """The text of every golden by path."""
    return {TEL002: csv_text(tel002_rows(estate)), RET003: csv_text(ret003_rows(estate))}


def main() -> int:
    """Compare the goldens with the estate, and write them when asked to."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-golden", action="store_true", help="write the CSV files again")
    update = parser.parse_args().update_golden
    sys.path.insert(0, str(FOLDER.parents[2] / "demo"))
    from estate.data import build

    old = []
    for path, text in goldens(build()).items():
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        old.append(path.name)
        if update:
            path.write_text(text, encoding="utf-8")
    print(f"{'Wrote' if update else 'Out of date'}: {', '.join(old) or 'nothing'}")  # noqa: T201
    return 0 if update or not old else 1


if __name__ == "__main__":
    sys.exit(main())
