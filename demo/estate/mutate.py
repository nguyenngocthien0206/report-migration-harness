"""Changes the legacy sources after the first load, as a running system would."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from estate.catalog import AS_OF
from estate.data import Row
from estate.files import Record, csv_text
from estate.sources import DROP_COLUMNS, DROPS

NEW_ORDERS = 20
GAP_ORDERS = 5
FIRST_NEW_ID = 900_000_000  # far from the generated ids, at any scale


@dataclass(slots=True)
class Changes:
    """Statements that DuckDB and SQL Server both run, and new files and API rows."""

    sales: list[str] = field(default_factory=list)
    marketing: list[str] = field(default_factory=list)
    duckdb_only: list[str] = field(default_factory=list)
    sqlserver_only: list[str] = field(default_factory=list)
    files: dict[Path, str] = field(default_factory=dict)
    api_rows: list[Row] = field(default_factory=list)
    summary: list[str] = field(default_factory=list)


def _order(number: int, at: dt.datetime, modified: dt.datetime, drifted: bool) -> list[str]:
    """Insert an order with one line."""
    product = number % 40 + 1
    amount = product * 55000
    values = (
        f"{number}, '{at.isoformat()}', 'HN ', {number % 200 + 1}, {amount},"
        f" 'F', '{modified.isoformat()}', 0"
    )
    columns = "OrderID, OrderDate, RegionCode, CustomerID, AmountVND, Status, ModifiedAt, IsDeleted"
    if drifted:
        columns, values = f"{columns}, SalesChannel", f"{values}, 'ONLINE'"
    return [
        f"INSERT INTO dbo.SalesOrder ({columns}) VALUES ({values})",
        "INSERT INTO dbo.SalesOrderLine (OrderID, LineNumber, ProductID, StoreID, Quantity,"
        f" LineAmountVND) VALUES ({number}, 1, {product}, 1, 1, {amount})",
    ]


def daily(record: Record) -> Changes:
    """One more day: new, changed and soft-deleted orders, ad spend and touchpoints."""
    day = AS_OF + dt.timedelta(days=record.mutations)
    start = dt.datetime.combine(day, dt.time(9))
    first = FIRST_NEW_ID + record.mutations * 1000
    changes = Changes()
    for index in range(NEW_ORDERS):
        at = start + dt.timedelta(minutes=7 * index)
        changes.sales += _order(first + index, at, at, record.drifted)
    stamp = (start + dt.timedelta(hours=9)).isoformat()
    changed = record.mutations * 10
    changes.sales += [
        f"UPDATE dbo.SalesOrder SET Status = 'C', ModifiedAt = '{stamp}'"
        f" WHERE OrderID BETWEEN {changed + 1} AND {changed + 5}",
        f"UPDATE dbo.SalesOrder SET IsDeleted = 1, ModifiedAt = '{stamp}'"
        f" WHERE OrderID BETWEEN {changed + 6} AND {changed + 8}",
    ]
    spend = [(day, f"CP{number:03d}", f"{number * 12}.50", 4000, 90) for number in (3, 4, 6)]
    changes.files[DROPS / f"adspend_{day.isoformat()}.csv"] = csv_text(DROP_COLUMNS, spend)
    changes.marketing += [
        "INSERT INTO dbo.AdSpendDaily (SpendDate, CampaignID, SpendUSD, Impressions, Clicks)"
        f" VALUES ('{day}', {int(code[2:])}, {usd}, {seen}, {clicks})"
        for _, code, usd, seen, clicks in spend
    ]
    for index in range(10):
        at = start + dt.timedelta(minutes=11 * index)
        number, visitor = first + index, first + index
        changes.marketing.append(
            "INSERT INTO dbo.Touchpoint (TouchpointID, VisitorID, CampaignID, ChannelCode,"
            f" TouchedAt) VALUES ({number}, {visitor}, 3, 'SEARCH', '{at.isoformat()}')"
        )
        changes.api_rows.append(
            {
                "touchpoint_id": number,
                "visitor_id": visitor,
                "campaign_id": 3,
                "channel_code": "SEARCH",
                "touched_at": f"{at.isoformat()}+07:00",
            }
        )
    changes.summary = [
        f"{day}: {NEW_ORDERS} new orders, 5 cancelled, 3 soft-deleted",
        "1 ad spend file, 10 touchpoints",
    ]
    return changes


def drift() -> Changes:
    """Change the schema of `SalesOrder`: one new column and one wider type."""
    return Changes(
        duckdb_only=[
            "ALTER TABLE dbo.SalesOrder ADD COLUMN SalesChannel VARCHAR",
            "ALTER TABLE dbo.SalesOrder ALTER COLUMN CustomerID TYPE BIGINT",
        ],
        sqlserver_only=[
            "ALTER TABLE dbo.SalesOrder ADD SalesChannel varchar(20) NULL",
            "ALTER TABLE dbo.SalesOrder ALTER COLUMN CustomerID bigint NOT NULL",
        ],
        summary=["SalesOrder: new column SalesChannel, CustomerID is now bigint"],
    )


def gap(record: Record) -> Changes:
    """Add June orders whose `ModifiedAt` is old, so an incremental load never sees them."""
    first = FIRST_NEW_ID + 500_000 + record.mutations * 1000
    old = dt.datetime(2026, 6, 10, 8)
    return Changes(
        sales=[
            statement
            for index in range(GAP_ORDERS)
            for statement in _order(
                first + index, old, old + dt.timedelta(minutes=index), record.drifted
            )
        ],
        summary=[f"{GAP_ORDERS} orders of 2026-06-10 that an incremental load misses"],
    )
