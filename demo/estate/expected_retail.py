"""Right answers of RET-001 to RET-003, computed without SQL."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from estate.catalog import Case
from estate.data import Estate, Row
from estate.tables import Off, Table, divide, money, ratio, view

VAT = Decimal("1.1")
TOP_PRODUCTS = ("RankNo", "ProductCode", "ProductName", "CategoryCode", "QuantityNet")


def _counts(order: Row) -> bool:
    return order["Status"] != "C" and not order["IsDeleted"]


def revenue_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.vw_ExportMonthlyRevenue`."""
    sums: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    for order in estate.rows("SalesDB", "SalesOrder"):
        if "cancelled" not in off and order["Status"] == "C":
            continue
        if "pending" in off and order["Status"] == "P":
            continue
        if "deleted" not in off and order["IsDeleted"]:
            continue
        region = order["RegionCode"]
        net = order["AmountVND"] if "vat" in off else divide(order["AmountVND"], VAT)
        month = order["OrderDate"].strftime("%Y-%m")
        sums[month, region if "region_trim" in off else region.rstrip()].append(net)
    columns = ("ReportMonth", "Region", "NetRevenueRaw", "OrderCount")
    rows = [(*key, sum(values, Decimal(0)), len(values)) for key, values in sums.items()]
    return view(columns, rows, case)


def revenue_report(estate: Estate, case: Case, off: Off) -> Table:
    """The sheet rounds the sum of a month and region."""
    result = revenue_oracle(estate, case, off)
    rows = [(month, region, money(raw, 0), count) for month, region, raw, count in result.rows]
    if "round_after_sum" in off:
        rounded: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
        for order in estate.rows("SalesDB", "SalesOrder"):
            if _counts(order):
                key = (order["OrderDate"].strftime("%Y-%m"), order["RegionCode"].rstrip())
                rounded[key] += money(divide(order["AmountVND"], VAT), 0)
        rows = [(month, region, rounded[month, region], n) for month, region, _, n in rows]
    return Table(("ReportMonth", "Region", "NetRevenue", "OrderCount"), tuple(rows))


def products_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.usp_ExportTopProducts`."""
    start: Any = case.parameters["FromDate"]
    end: Any = case.parameters["ToDate"]
    top: Any = case.parameters["TopN"]
    orders = {
        order["OrderID"]: order for order in estate.rows("SalesDB", "SalesOrder") if _counts(order)
    }
    lines = {
        (line["OrderID"], line["LineNumber"]): line
        for line in estate.rows("SalesDB", "SalesOrderLine")
        if line["OrderID"] in orders
    }
    quantity: dict[int, int] = defaultdict(int)
    revenue: dict[int, Decimal] = defaultdict(Decimal)
    for line in lines.values():
        if start <= orders[line["OrderID"]]["OrderDate"].date() <= end:
            quantity[line["ProductID"]] += line["Quantity"]
            revenue[line["ProductID"]] += line["LineAmountVND"]
    for back in estate.rows("SalesDB", "SalesReturn"):
        sold = lines.get((back["OrderID"], back["LineNumber"]))
        if sold is None:
            continue
        at = orders[back["OrderID"]]["OrderDate"] if "return_date" in off else back["ReturnDate"]
        if start <= at.date() <= end:
            quantity[sold["ProductID"]] -= back["Quantity"]
            revenue[sold["ProductID"]] -= back["RefundAmountVND"]
    products = {row["ProductID"]: row for row in estate.rows("SalesDB", "Product")}

    def order_of(number: int) -> tuple[Decimal, Any]:
        tie = number if "tie_by_code" in off else products[number]["ProductCode"]
        return -revenue[number], tie

    rows = [
        (
            rank,
            products[number]["ProductCode"],
            products[number]["ProductName"],
            products[number]["CategoryCode"],
            quantity[number],
            money(revenue[number]),
        )
        for rank, number in enumerate(sorted(revenue, key=order_of)[:top], start=1)
    ]
    return Table((*TOP_PRODUCTS, "RevenueNetVND"), tuple(rows))


def products_report(estate: Estate, case: Case, off: Off) -> Table:
    """The pivot hides gifts."""
    result = products_oracle(estate, case, off)
    at = result.columns.index("CategoryCode")
    keep = [row for row in result.rows if "gift_excluded" in off or row[at] != "GIFT"]
    return Table(result.columns, tuple(keep))


def _quarter(name: str) -> tuple[dt.date, dt.date]:
    first = dt.date(int(name[:4]), int(name[5]) * 3 - 2, 1)
    after = dt.date(first.year + (first.month == 10), (first.month + 2) % 12 + 1, 1)
    return first, after - dt.timedelta(days=1)


def turnover_oracle(estate: Estate, case: Case, off: Off) -> Table:
    """`dbo.usp_ExportInventoryTurnover`."""
    first, last = _quarter(str(case.parameters["Quarter"]))
    before = first - dt.timedelta(days=1)
    cost = {row["ProductID"]: row["UnitCostVND"] for row in estate.rows("SalesDB", "Product")}
    in_quarter = {
        order["OrderID"]
        for order in estate.rows("SalesDB", "SalesOrder")
        if _counts(order) and first <= order["OrderDate"].date() <= last
    }
    cogs: dict[int, Decimal] = defaultdict(Decimal)
    for line in estate.rows("SalesDB", "SalesOrderLine"):
        if line["OrderID"] in in_quarter:
            cogs[line["StoreID"]] += line["Quantity"] * cost[line["ProductID"]]
    stock: dict[int, Decimal] = defaultdict(Decimal)
    used: set[dt.date] = {before, last}
    if "average_of_ends" in off:  # every month end instead
        dates = {row["SnapshotDate"] for row in estate.rows("SalesDB", "InventorySnapshot")}
        used = {date for date in dates if before <= date <= last}
    for row in estate.rows("SalesDB", "InventorySnapshot"):
        if row["SnapshotDate"] in used:
            stock[row["StoreID"]] += row["QuantityOnHand"] * row["UnitCostVND"]
    rows = []
    for store in sorted(estate.rows("SalesDB", "Store"), key=lambda row: row["StoreCode"]):
        number = store["StoreID"]
        average = stock[number] / len(used)
        closed = store["ClosedDate"] is not None and store["ClosedDate"] <= last
        rows.append(
            (
                store["StoreCode"],
                store["StoreName"],
                "CLOSED" if closed else "OPEN",
                money(cogs[number]),
                money(average),
                ratio(cogs[number], average),
            )
        )
    columns = ("StoreCode", "StoreName", "StoreStatus", "CogsVND", "AvgInventoryVND", "Turnover")
    return Table(columns, tuple(rows))


def turnover_report(estate: Estate, case: Case, off: Off) -> Table:
    """The macro deletes the rows of closed stores."""
    result = turnover_oracle(estate, case, off)
    at = result.columns.index("StoreStatus")
    keep = [row for row in result.rows if "closed_stores" in off or row[at] != "CLOSED"]
    return Table(result.columns, tuple(keep))
