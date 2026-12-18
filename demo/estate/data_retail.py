"""Rows of SalesDB."""

from __future__ import annotations

import calendar
import datetime as dt
import random
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from estate.catalog import AS_OF

type Row = dict[str, Any]

MONTHS = [(2026, month) for month in range(1, 7)]
# Padded, as `char(3)` returns them.
ORDERS_PER_MONTH = {"HN ": 130, "HCM": 200, "DN ": 60}
# Net revenue of February that finance closed (docs/examples/control-figure.yaml).
FEBRUARY_NET = {"HN ": 301_250_000, "HCM": 512_800_000, "DN ": 120_450_000}
CATEGORIES = {
    "DIENTU": ("Tai nghe", 890_000),
    "GIADUNG": ("Nồi cơm", 1_250_000),
    "THOITRANG": ("Áo khoác", 420_000),
    "MYPHAM": ("Kem dưỡng", 310_000),
    "GIFT": ("Giỏ quà", 1_100_000),
}
# Always sold together, in equal numbers, and never returned: their revenue ties in every period.
# The higher code has the lower id, so a tie broken by id gives another order.
TWINS = {7: "SP-118", 8: "SP-117"}
STORES = {"HN ": "Hà Nội", "HCM": "Hồ Chí Minh", "DN ": "Đà Nẵng"}
CLOSED = {3: dt.date(2026, 2, 20), 6: dt.date(2026, 5, 15)}
LATEST = dt.datetime.combine(AS_OF, dt.time()) - dt.timedelta(minutes=1)


def build(rng: random.Random, scale: int) -> dict[str, list[Row]]:
    """Build the tables of the retail system."""
    products = _products(rng)
    stores = _stores()
    customers = [
        {
            "CustomerID": number,
            "CustomerName": f"Khách hàng mẫu {number:04d}",
            "Email": f"customer{number:04d}@example.com",
        }
        for number in range(1, 200 * scale + 1)
    ]
    orders: list[Row] = []
    lines: list[Row] = []
    for year, month in MONTHS:
        for region, count in ORDERS_PER_MONTH.items():
            open_stores = [
                store["StoreID"]
                for store in stores
                if store["RegionCode"] == region and store["ClosedDate"] is None
            ]
            closing = [
                store
                for store in stores
                if store["RegionCode"] == region and store["ClosedDate"] is not None
            ]
            new_orders, new_lines = [], []
            size = count * scale * (100 if month == 2 else rng.randint(88, 115)) // 100
            for index in range(size):
                at = _order_time(rng, year, month, index)
                order = _order(rng, len(orders) + index + 1, at, region, len(customers))
                # The first orders are plain, so that every month can be balanced.
                if index < 3:
                    order |= {"Status": "F", "IsDeleted": False}
                places = open_stores + [
                    store["StoreID"] for store in closing if at.date() < store["ClosedDate"]
                ]
                new_orders.append(order)
                new_lines += _lines(rng, order["OrderID"], products, places)
            if month == 2:
                _match(new_orders, new_lines, Decimal(FEBRUARY_NET[region] * scale))
            orders += new_orders
            lines += new_lines
    amounts: dict[int, Decimal] = {}
    for line in lines:
        amounts[line["OrderID"]] = amounts.get(line["OrderID"], Decimal(0)) + line["LineAmountVND"]
    for order in orders:
        order["AmountVND"] = amounts[order["OrderID"]]
    return {
        "SalesOrder": orders,
        "SalesOrderLine": lines,
        "SalesReturn": _returns(rng, orders, lines),
        "Product": products,
        "Store": stores,
        "InventorySnapshot": _snapshots(rng, products, stores),
        "Customer": customers,
    }


def _products(rng: random.Random) -> list[Row]:
    rows = []
    for number in range(1, 41):
        category = list(CATEGORIES)[number % len(CATEGORIES)]
        name, base = CATEGORIES[category]
        rows.append(
            {
                "ProductID": number,
                "ProductCode": TWINS.get(number, f"SP-{200 + number}"),
                "ProductName": f"{name} mẫu {number:02d}",
                "CategoryCode": category,
                "UnitCostVND": Decimal(base * rng.randint(45, 160) // 100),
            }
        )
    return rows


def _stores() -> list[Row]:
    rows = []
    for number in range(1, 10):
        region = list(STORES)[(number - 1) // 3]
        rows.append(
            {
                "StoreID": number,
                "StoreCode": f"CH{number:02d}",
                "StoreName": f"Cửa hàng mẫu {STORES[region]} {(number - 1) % 3 + 1}",
                "RegionCode": region,
                "ClosedDate": CLOSED.get(number),
            }
        )
    return rows


def _order_time(rng: random.Random, year: int, month: int, index: int) -> dt.datetime:
    last = calendar.monthrange(year, month)[1]
    # The first two orders of a month sit on its edges, where a wrong bound loses them.
    if index == 0:
        return dt.datetime(year, month, 1, 0, 0, 30)
    if index == 1:
        return dt.datetime(year, month, last, 23, 59, 30)
    return dt.datetime(
        year,
        month,
        rng.randint(1, last),
        rng.randint(7, 22),
        rng.randint(0, 59),
        rng.randint(0, 59),
    )


def _order(rng: random.Random, number: int, at: dt.datetime, region: str, customers: int) -> Row:
    later = at + dt.timedelta(minutes=rng.randint(1, 60 * 24 * 5))
    return {
        "OrderID": number,
        "OrderDate": at,
        "RegionCode": region,
        "CustomerID": rng.randint(1, customers),
        "AmountVND": Decimal(0),
        "Status": rng.choices("FPC", weights=(82, 8, 10))[0],
        "ModifiedAt": min(later, LATEST),
        "IsDeleted": rng.random() < 0.02,
    }


def _lines(rng: random.Random, order: int, products: list[Row], stores: list[int]) -> list[Row]:
    store = rng.choice(stores)
    chosen = rng.sample([item["ProductID"] for item in products], rng.randint(1, 3))
    if set(chosen) & set(TWINS):
        chosen = [number for number in chosen if number not in TWINS] + list(TWINS)
    by_id = {item["ProductID"]: item for item in products}
    twin_quantity, twin_price = rng.randint(1, 3), Decimal(rng.randint(500, 1000) * 1000)
    rows = []
    for position, number in enumerate(chosen, start=1):
        quantity = rng.randint(1, 3)
        # Prices are not multiples of 11, so removing VAT leaves decimals to round.
        price = (by_id[number]["UnitCostVND"] * rng.randint(125, 190) / 100).quantize(Decimal(1))
        if number in TWINS:
            quantity, price = twin_quantity, twin_price
        rows.append(
            {
                "OrderID": order,
                "LineNumber": position,
                "ProductID": number,
                "StoreID": store,
                "Quantity": quantity,
                "LineAmountVND": price * quantity,
            }
        )
    return rows


def _match(orders: list[Row], lines: list[Row], net: Decimal) -> None:
    """Scale the amounts so that the orders that count add up to a net revenue."""
    counted = {
        order["OrderID"] for order in orders if order["Status"] != "C" and not order["IsDeleted"]
    }
    target = net * 11 / 10
    ratio = target / sum(line["LineAmountVND"] for line in lines if line["OrderID"] in counted)
    for line in lines:
        line["LineAmountVND"] = (line["LineAmountVND"] * ratio).quantize(Decimal(1), ROUND_HALF_UP)
    rest = target - sum(line["LineAmountVND"] for line in lines if line["OrderID"] in counted)
    free = next(
        line for line in lines if line["OrderID"] in counted and line["ProductID"] not in TWINS
    )
    free["LineAmountVND"] += rest


def _returns(rng: random.Random, orders: list[Row], lines: list[Row]) -> list[Row]:
    sold = {order["OrderID"]: order for order in orders if order["Status"] == "F"}
    rows: list[Row] = []
    for line in lines:
        order = sold.get(line["OrderID"])
        if order is None or line["ProductID"] in TWINS or rng.random() >= 0.06:
            continue
        at = order["OrderDate"] + dt.timedelta(days=rng.randint(1, 45), minutes=rng.randint(0, 90))
        if at > LATEST:
            continue
        quantity = rng.randint(1, line["Quantity"])
        refund = line["LineAmountVND"] * quantity / line["Quantity"]
        rows.append(
            {
                "ReturnID": len(rows) + 1,
                "OrderID": line["OrderID"],
                "LineNumber": line["LineNumber"],
                "ReturnDate": at,
                "Quantity": quantity,
                "RefundAmountVND": refund.quantize(Decimal(1), ROUND_HALF_UP),
            }
        )
    return rows


def _snapshots(rng: random.Random, products: list[Row], stores: list[Row]) -> list[Row]:
    dates = [dt.date(2025, 12, 31)]
    dates += [dt.date(year, month, calendar.monthrange(year, month)[1]) for year, month in MONTHS]
    rows = []
    for date in dates:
        for store in stores:
            if store["ClosedDate"] is not None and store["ClosedDate"] <= date:
                continue
            level = rng.randint(6, 30)
            rows += [
                {
                    "SnapshotDate": date,
                    "StoreID": store["StoreID"],
                    "ProductID": product["ProductID"],
                    "QuantityOnHand": rng.randint(0, level),
                    "UnitCostVND": product["UnitCostVND"],
                }
                for product in products
            ]
    return rows
