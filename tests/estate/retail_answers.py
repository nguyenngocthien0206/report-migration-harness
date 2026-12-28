"""What the retail marts must hold, computed from the demo estate without SQL.

`tests/acceptance/test_criterion_27.py` fills the marts with it, so that a report is judged on
numbers that no transform of the harness made. Keys are the column names of the marts. The rules
come from `demo/estate/expected_retail.py`, which has the legacy answers; the monthly product sales
have no legacy report, so they are added up here.
"""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from decimal import Decimal
from typing import Any

from estate_support import built

from estate.catalog import Case
from estate.data import Estate
from estate.expected_retail import products_oracle, revenue_report, turnover_report

type Row = dict[str, Any]

EVERYTHING = 10_000  # more products than there are
GIFT = "GIFT"
TURNOVER = (
    "store_code",
    "store_name",
    "cost_of_goods_sold",
    "average_inventory_value",
    "inventory_turnover",
)


def last_day(first: dt.date, months: int) -> dt.date:
    """The last day of a period of some months within one year."""
    month = first.month + months - 1
    return dt.date(first.year, month, calendar.monthrange(first.year, month)[1])


def periods() -> list[tuple[str, dt.date, dt.date]]:
    """The months and quarters of the first half of 2026, which has all sales and returns."""
    months = [("month", first := dt.date(2026, n, 1), last_day(first, 1)) for n in range(1, 7)]
    return months + [("quarter", first := dt.date(2026, n, 1), last_day(first, 3)) for n in (1, 4)]


def revenue_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.retail.monthly_net_revenue`: every month and region, rounded after adding up."""
    columns = ("report_month", "region", "net_revenue", "order_count")
    answer = revenue_report(estate or built(), Case("all"), ())
    return [dict(zip(columns, values, strict=True)) for values in answer.rows]


def product_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.retail.top_products`: every product of a period; a hidden gift leaves a gap."""
    columns = (
        "rank_number",
        "product_code",
        "product_name",
        "category_code",
        "quantity_net",
        "revenue_net",
    )
    rows = []
    for kind, first, last in periods():
        case = Case("any", {"FromDate": first, "ToDate": last, "TopN": EVERYTHING})
        for values in products_oracle(estate or built(), case, ()).rows:
            row = dict(zip(columns, values, strict=True))
            if row["category_code"] != GIFT:
                rows.append({"period_type": kind, "period_start_date": first, **row})
    return rows


def turnover_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.retail.inventory_turnover`: both quarters, without the stores closed by their end."""
    rows = []
    for number, first in ((1, dt.date(2026, 1, 1)), (2, dt.date(2026, 4, 1))):
        case = Case("any", {"Quarter": f"2026Q{number}"})
        for code, name, _status, *numbers in turnover_report(estate or built(), case, ()).rows:
            row = dict(zip(TURNOVER, (code, name, *numbers), strict=True))
            rows.append({"quarter_start_date": first, **row})
    return rows


def sales_rows(estate: Estate | None = None) -> list[Row]:
    """`mart.retail.product_sales_monthly`: sales by order date, returns by the date they came."""
    estate = estate or built()
    orders = {
        row["OrderID"]: row
        for row in estate.rows("SalesDB", "SalesOrder")
        if row["Status"] != "C" and not row["IsDeleted"]
    }
    products = {row["ProductID"]: row for row in estate.rows("SalesDB", "Product")}
    sold: dict[tuple[int, int], int] = {}
    found: dict[tuple[dt.date, int], list[Any]] = defaultdict(
        lambda: [0, Decimal("0.00"), 0, Decimal("0.00")]
    )
    for line in estate.rows("SalesDB", "SalesOrderLine"):
        if (order := orders.get(line["OrderID"])) is None:
            continue
        sold[line["OrderID"], line["LineNumber"]] = line["ProductID"]
        cell = found[order["OrderDate"].date().replace(day=1), line["ProductID"]]
        cell[0] += line["Quantity"]
        cell[1] += line["LineAmountVND"]
    for back in estate.rows("SalesDB", "SalesReturn"):
        if (product := sold.get((back["OrderID"], back["LineNumber"]))) is None:
            continue
        cell = found[back["ReturnDate"].date().replace(day=1), product]
        cell[2] += back["Quantity"]
        cell[3] += back["RefundAmountVND"]
    names = ("units_sold", "gross_merchandise_value", "units_returned", "refund_amount")
    return [
        {
            "sales_month_date": month,
            "product_code": products[number]["ProductCode"],
            "category_code": products[number]["CategoryCode"],
            **dict(zip(names, values, strict=True)),
        }
        for (month, number), values in sorted(found.items())
    ]
