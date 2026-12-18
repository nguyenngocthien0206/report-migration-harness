"""The right answers of the 8 reports: every hidden rule matters, and each one is checked by hand.

Solved when (legacy-estate): every quirk in SPEC 15.5 exists in the generated SQL or workbook. A
quirk only exists when the numbers change without it. The small estates below are worked out by
hand from `demo/README.md`, at the bounds where a plausible wrong rule gives another number.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest
from estate_support import (
    ALL_CASES,
    ALL_QUIRKS,
    DATABASE_QUIRKS,
    EXCEL_QUIRKS,
    Row,
    built,
    daily_rows,
    day,
    moment,
    readme_results,
    sim_prefixes,
    subscriber,
    usage,
)

from estate.catalog import REPORTS
from estate.data import Estate
from estate.expected import oracle, report

ONE_SECOND = dt.timedelta(seconds=1)


def case_names(report_id: str) -> list[str]:
    return [case.name for case in REPORTS[report_id].cases]


# --- every quirk changes what people read -------------------------------------------------------


@pytest.mark.parametrize(("report_id", "quirk"), ALL_QUIRKS)
def test_switching_a_quirk_off_changes_the_report(report_id: str, quirk: str) -> None:
    assert any(
        report(built(), report_id, case, off={quirk}) != report(built(), report_id, case)
        for case in case_names(report_id)
    ), f"nobody would notice when {quirk} is lost"


@pytest.mark.parametrize(("report_id", "quirk"), DATABASE_QUIRKS)
def test_switching_a_quirk_of_the_database_off_changes_the_oracle(
    report_id: str, quirk: str
) -> None:
    assert any(
        oracle(built(), report_id, case, off={quirk}) != oracle(built(), report_id, case)
        for case in case_names(report_id)
    )


@pytest.mark.parametrize(("report_id", "quirk"), EXCEL_QUIRKS)
def test_a_quirk_of_the_workbook_is_not_in_the_oracle(report_id: str, quirk: str) -> None:
    for case in case_names(report_id):
        without = oracle(built(), report_id, case, off={quirk})
        assert without == oracle(built(), report_id, case)


def test_every_report_has_quirks_and_two_cases() -> None:
    assert len(REPORTS) == 8
    assert all(len(r.cases) >= 2 and r.quirks for r in REPORTS.values())


@pytest.mark.parametrize(("report_id", "case"), ALL_CASES)
def test_results_have_the_documented_columns(report_id: str, case: str) -> None:
    table = oracle(built(), report_id, case)
    assert list(table.columns) == readme_results()[report_id]
    assert table.rows
    assert report(built(), report_id, case).rows
    assert {len(row) for row in table.rows} == {len(table.columns)}


@pytest.mark.parametrize(
    ("report_id", "case"), [c for c in ALL_CASES if REPORTS[c[0]].kind == "view"]
)
def test_rows_of_views_are_sorted(report_id: str, case: str) -> None:
    rows = list(oracle(built(), report_id, case).rows)
    assert rows == sorted(rows)


# --- small estates: SalesDB ---------------------------------------------------------------------


def order(
    number: int,
    at: str,
    amount: str = "110",
    region: str = "HN ",
    status: str = "F",
    deleted: int = 0,
) -> Row:
    return {
        "OrderID": number,
        "OrderDate": moment(at),
        "RegionCode": region,
        "CustomerID": 1,
        "AmountVND": Decimal(amount),
        "Status": status,
        "ModifiedAt": moment(at),
        "IsDeleted": deleted,
    }


def line(
    order_id: int, product: int, quantity: int, amount: str = "0", store: int = 1, number: int = 1
) -> Row:
    return {
        "OrderID": order_id,
        "LineNumber": number,
        "ProductID": product,
        "StoreID": store,
        "Quantity": quantity,
        "LineAmountVND": Decimal(amount),
    }


def sales_return(number: int, order_id: int, at: str, quantity: int, refund: str) -> Row:
    return {
        "ReturnID": number,
        "OrderID": order_id,
        "LineNumber": 1,
        "ReturnDate": moment(at),
        "Quantity": quantity,
        "RefundAmountVND": Decimal(refund),
    }


def product(number: int, code: str, category: str = "FOOD", cost: str = "10") -> Row:
    return {
        "ProductID": number,
        "ProductCode": code,
        "ProductName": f"Product {code}",
        "CategoryCode": category,
        "UnitCostVND": Decimal(cost),
    }


def store(number: int, closed: str | None = None) -> Row:
    return {
        "StoreID": number,
        "StoreCode": f"S{number}",
        "StoreName": f"Store {number}",
        "RegionCode": "HN ",
        "ClosedDate": day(closed) if closed else None,
    }


def stock(on: str, quantity: int, cost: str = "10", store_id: int = 1, product_id: int = 1) -> Row:
    return {
        "SnapshotDate": day(on),
        "StoreID": store_id,
        "ProductID": product_id,
        "QuantityOnHand": quantity,
        "UnitCostVND": Decimal(cost),
    }


def sales(**tables: list[Row]) -> Estate:
    return Estate(tables={"SalesDB": tables})


# --- RET-001 ------------------------------------------------------------------------------------


def test_ret_001_counts_pending_but_not_cancelled_or_deleted_orders() -> None:
    estate = sales(
        SalesOrder=[
            order(1, "2026-02-10", "110"),
            order(2, "2026-02-11", "220", status="P"),
            order(3, "2026-02-12", "1100", status="C"),
            order(4, "2026-02-13", "11000", deleted=1),
            order(5, "2026-02-14", "110000", status="C", deleted=1),
        ]
    )
    assert oracle(estate, "RET-001", "feb_boundary").rows == (("2026-02", "HN", Decimal(300), 2),)


def test_ret_001_groups_by_month_and_trimmed_region() -> None:
    estate = sales(
        SalesOrder=[
            order(1, "2026-01-31T23:59:59", "11", region="DN "),
            order(2, "2026-02-01T00:00:00", "22", region="DN "),
            order(3, "2026-02-28T23:59:59", "33", region="DN "),
            order(4, "2026-02-28T12:00:00", "44", region="HCM"),
            order(5, "2026-03-01T00:00:00", "55", region="HCM"),
        ]
    )
    january = ("2026-01", "DN", Decimal(10), 1)
    february = (("2026-02", "DN", Decimal(50), 2), ("2026-02", "HCM", Decimal(40), 1))
    march = ("2026-03", "HCM", Decimal(50), 1)
    assert oracle(estate, "RET-001", "feb_boundary").rows == february
    assert oracle(estate, "RET-001", "h1_2026").rows == (january, *february, march)


def test_ret_001_rounds_after_the_sum_and_half_away_from_zero() -> None:
    estate = sales(
        SalesOrder=[
            # 0.5 + 0.5: 1 after the sum, but 2 (or 0) when each order is rounded.
            order(1, "2026-02-10", "0.55", region="DN "),
            order(2, "2026-02-10", "0.55", region="DN "),
            # 2.5: Excel gives 3, rounding half to even gives 2.
            order(3, "2026-02-10", "2.75", region="HN "),
        ]
    )
    rows = report(estate, "RET-001", "feb_boundary").dicts()
    assert {row["Region"]: row["NetRevenue"] for row in rows} == {"DN": 1, "HN": 3}
    raw = oracle(estate, "RET-001", "feb_boundary").dicts()
    assert {row["Region"]: row["NetRevenueRaw"] for row in raw} == {"DN": 1, "HN": Decimal("2.5")}


# --- RET-002 ------------------------------------------------------------------------------------


def by_product(estate: Estate, case: str = "mar_2026") -> dict[str, tuple[Any, ...]]:
    return {
        row["ProductCode"]: (row["RankNo"], row["QuantityNet"], row["RevenueNetVND"])
        for row in oracle(estate, "RET-002", case).dicts()
    }


def test_ret_002_includes_both_dates_of_the_range() -> None:
    estate = sales(
        Product=[product(1, "A")],
        SalesOrder=[
            order(1, "2026-02-28T23:59:59"),
            order(2, "2026-03-01T00:00:00"),
            order(3, "2026-03-31T23:59:59"),
            order(4, "2026-04-01T00:00:00"),
        ],
        SalesOrderLine=[
            line(1, 1, 1, "1"),
            line(2, 1, 10, "10"),
            line(3, 1, 100, "100"),
            line(4, 1, 1000, "1000"),
        ],
    )
    assert by_product(estate) == {"A": (1, 110, 110)}


def test_ret_002_counts_returns_by_return_date_whatever_the_date_of_the_order() -> None:
    estate = sales(
        Product=[product(1, "A"), product(2, "B"), product(3, "C")],
        SalesOrder=[order(1, "2026-02-10"), order(2, "2026-03-10"), order(3, "2026-03-11")],
        SalesOrderLine=[line(1, 1, 5, "500"), line(2, 2, 5, "500"), line(3, 3, 5, "500")],
        SalesReturn=[
            sales_return(1, 1, "2026-03-31T23:59:59", 2, "200"),  # sold in February
            sales_return(2, 2, "2026-04-01T00:00:00", 2, "200"),  # returned in April
            sales_return(3, 3, "2026-03-01T00:00:00", 1, "100"),
        ],
    )
    assert by_product(estate) == {"B": (1, 5, 500), "C": (2, 4, 400), "A": (3, -2, -200)}


def test_ret_002_ignores_cancelled_and_deleted_orders_also_for_their_returns() -> None:
    estate = sales(
        Product=[product(1, "A"), product(2, "B"), product(3, "C")],
        SalesOrder=[
            order(1, "2026-03-10", status="P"),
            order(2, "2026-03-10", status="C"),
            order(3, "2026-03-10", deleted=1),
        ],
        SalesOrderLine=[line(1, 1, 3, "300"), line(2, 2, 5, "500"), line(3, 3, 5, "500")],
        SalesReturn=[
            sales_return(1, 1, "2026-03-12", 1, "100"),
            sales_return(2, 2, "2026-03-12", 1, "100"),
            sales_return(3, 3, "2026-03-12", 1, "100"),
        ],
    )
    assert by_product(estate) == {"A": (1, 2, 200)}


def test_ret_002_ranks_ties_by_product_code_up_to_the_last_place() -> None:
    codes = ["K", "J", "I", "H", "G", "F", "E", "D", "C", "B", "A"]
    estate = sales(
        Product=[product(number, code) for number, code in enumerate(codes, 1)],
        SalesOrder=[order(1, "2026-03-10")],
        # The same revenue for all 11, except for J, which is better.
        SalesOrderLine=[
            line(1, number, number, "200" if code == "J" else "100", number=number)
            for number, code in enumerate(codes, 1)
        ],
    )
    rows = oracle(estate, "RET-002", "mar_2026").dicts()
    assert [row["ProductCode"] for row in rows] == ["J", *"ABCDEFGHI"]  # K is number 11
    assert [row["RankNo"] for row in rows] == list(range(1, 11))


def test_ret_002_top_n_is_a_parameter_of_the_case() -> None:
    estate = sales(
        Product=[product(number, f"P{number:02}") for number in range(1, 26)],
        SalesOrder=[order(1, "2026-04-01")],
        SalesOrderLine=[line(1, n, 1, str(n), number=n) for n in range(1, 26)],
    )
    assert len(oracle(estate, "RET-002", "q2_2026").rows) == 20


def test_ret_002_hides_gifts_only_in_the_workbook_and_fills_no_gap() -> None:
    codes = [f"P{number:02}" for number in range(1, 12)]
    estate = sales(
        Product=[
            product(number, code, "GIFT" if number == 2 else "FOOD")
            for number, code in enumerate(codes, 1)
        ],
        SalesOrder=[order(1, "2026-03-10")],
        SalesOrderLine=[line(1, n, 1, str(1000 - n), number=n) for n in range(1, 12)],
    )
    assert list(by_product(estate)) == codes[:10]
    shown = [row["ProductCode"] for row in report(estate, "RET-002", "mar_2026").dicts()]
    assert shown == [code for code in codes[:10] if code != "P02"]


# --- RET-003 ------------------------------------------------------------------------------------


def by_store(estate: Estate, case: str) -> dict[str, Row]:
    return {row["StoreCode"]: row for row in oracle(estate, "RET-003", case).dicts()}


def test_ret_003_averages_the_snapshots_at_both_ends_of_the_quarter() -> None:
    estate = sales(
        Store=[store(1)],
        Product=[product(1, "A", cost="7"), product(2, "B", cost="100")],
        SalesOrder=[order(1, "2026-02-10")],
        SalesOrderLine=[line(1, 1, 10), line(1, 2, 2, number=2)],
        InventorySnapshot=[
            stock("2025-12-31", 10, "5"),  # 50, plus 50 of the other product
            stock("2025-12-31", 1, "50", product_id=2),
            stock("2026-01-31", 9999),
            stock("2026-02-28", 9999),
            stock("2026-03-31", 20, "25"),  # 500
            stock("2026-04-30", 9999),
            stock("2026-06-30", 10, "20"),  # 200
        ],
    )
    first = by_store(estate, "2026q1")["S1"]
    # 10 x 7 + 2 x 100 = 270 at the cost of the product, (100 + 500) / 2 = 300 of the snapshots
    assert (first["CogsVND"], first["AvgInventoryVND"]) == (270, 300)
    assert first["Turnover"] == Decimal("0.9000")
    second = by_store(estate, "2026q2")["S1"]
    assert (second["CogsVND"], second["AvgInventoryVND"], second["Turnover"]) == (0, 350, 0)


def test_ret_003_quarter_ends_belong_to_the_quarter_and_returns_do_not_count() -> None:
    estate = sales(
        Store=[store(1)],
        Product=[product(1, "A", cost="1")],
        SalesOrder=[
            order(1, "2026-01-01T00:00:00"),
            order(2, "2026-03-31T23:59:59", status="P"),
            order(3, "2026-04-01T00:00:00"),
            order(4, "2026-06-30T23:59:59"),
            order(5, "2026-07-01T00:00:00"),
            order(6, "2026-02-01", status="C"),
            order(7, "2026-02-01", deleted=1),
        ],
        SalesOrderLine=[line(number, 1, 10 ** (number - 1)) for number in range(1, 8)],
        SalesReturn=[sales_return(1, 1, "2026-02-01", 1, "1")],
        InventorySnapshot=[stock(on, 3, "1") for on in ("2025-12-31", "2026-03-31", "2026-06-30")],
    )
    assert by_store(estate, "2026q1")["S1"]["CogsVND"] == 11
    assert by_store(estate, "2026q2")["S1"]["CogsVND"] == 1100
    assert by_store(estate, "2026q1")["S1"]["Turnover"] == Decimal("3.6667")  # 11 / 3


def test_ret_003_a_store_is_closed_from_the_last_day_of_the_quarter_on() -> None:
    stores = [store(1), store(2, "2026-03-30"), store(3, "2026-03-31"), store(4, "2026-04-01")]
    estate = sales(
        Store=stores,
        Product=[product(1, "A")],
        SalesOrder=[order(1, "2026-01-10")],
        SalesOrderLine=[line(1, 1, 1, store=n, number=n) for n in range(1, 5)],
        InventorySnapshot=[
            stock(on, 1, store_id=n)
            for on in ("2025-12-31", "2026-03-31", "2026-06-30")
            for n in range(1, 5)
        ],
    )
    found = {code: row["StoreStatus"] for code, row in by_store(estate, "2026q1").items()}
    assert found == {"S1": "OPEN", "S2": "CLOSED", "S3": "CLOSED", "S4": "OPEN"}
    shown = {row["StoreCode"] for row in report(estate, "RET-003", "2026q1").dicts()}
    assert shown == {"S1", "S4"}
    assert {row["StoreCode"] for row in report(estate, "RET-003", "2026q2").dicts()} == {"S1"}


def test_ret_003_turnover_is_null_without_inventory() -> None:
    estate = sales(
        Store=[store(1)],
        Product=[product(1, "A")],
        SalesOrder=[order(1, "2026-01-10")],
        SalesOrderLine=[line(1, 1, 1)],
        InventorySnapshot=[stock("2025-12-31", 0), stock("2026-03-31", 0)],
    )
    assert by_store(estate, "2026q1")["S1"]["CogsVND"] == 10
    assert by_store(estate, "2026q1")["S1"]["Turnover"] is None


def test_ret_003_divides_by_the_average_before_it_is_rounded() -> None:
    estate = sales(
        Store=[store(1)],
        Product=[product(1, "A", cost="1")],
        SalesOrder=[order(1, "2026-01-10")],
        SalesOrderLine=[line(1, 1, 1)],
        InventorySnapshot=[stock("2025-12-31", 1, "0.01"), stock("2026-03-31", 0)],
    )
    row = by_store(estate, "2026q1")["S1"]
    # The average is 0.005. Dividing by the 0.01 that is shown would give 100.
    assert (row["AvgInventoryVND"], row["Turnover"]) == (Decimal("0.01"), 200)


# --- TEL-001 ------------------------------------------------------------------------------------


def test_tel_001_divides_active_days_by_the_days_of_the_month() -> None:
    estate = Estate(
        tables={
            "BssDB": {
                "Subscriber": [
                    subscriber(1, prefix="840011"),
                    subscriber(2, prefix="840011"),
                    subscriber(3, prefix="840012"),
                ],
                "UsageDaily": [
                    # January, 31 days: 31 + 15 rows of the first prefix.
                    *(usage(1, f"2026-01-{d:02}", "2") for d in range(1, 32)),
                    *(usage(2, f"2026-01-{d:02}", "0") for d in range(17, 32)),
                    # February, 28 days.
                    *(usage(1, f"2026-02-{d:02}", "10.5") for d in range(15, 29)),
                    usage(3, "2026-02-28", "7"),
                    usage(3, "2026-03-01", "8"),
                ],
            }
        }
    )
    january = ("2026-01", "840011", Decimal(62), Decimal("1.4839"))  # 46 / 31 = 1.48387
    february = (
        ("2026-02", "840011", Decimal(147), Decimal("0.5")),
        ("2026-02", "840012", Decimal(7), Decimal("0.0357")),
    )
    march = ("2026-03", "840012", Decimal(8), Decimal("0.0323"))
    assert oracle(estate, "TEL-001", "feb_boundary").rows == february
    assert oracle(estate, "TEL-001", "h1_2026").rows == (january, *february, march)


def test_tel_001_shows_thousand_vnd_without_test_sims() -> None:
    (normal, *_), (hidden, *_) = sim_prefixes()
    estate = Estate(
        tables={
            "BssDB": {
                "Subscriber": [subscriber(1, prefix=normal), subscriber(2, prefix=hidden)],
                "UsageDaily": [
                    *(usage(1, f"2026-02-{d:02}", "1500") for d in range(1, 15)),
                    *(usage(2, f"2026-02-{d:02}", "9000") for d in range(1, 29)),
                ],
            }
        }
    )
    assert len(oracle(estate, "TEL-001", "feb_boundary").rows) == 2
    (row,) = report(estate, "TEL-001", "feb_boundary").dicts()
    # 14 x 1500 = 21 000 VND; 14 rows in 28 days = 0.5 active a day; 21 / 0.5 = 42
    assert (row["ReportMonth"], row["RevenueKVND"], row["AvgDailyActives"], row["ARPU"]) == (
        "2026-02",
        21,
        Decimal("0.5"),
        42,
    )


# --- TEL-002 ------------------------------------------------------------------------------------


def recharge(
    number: int, subscriber_id: int, at_utc: str, amount: str = "10", code: str = "BANK"
) -> Row:
    return {
        "RechargeID": number,
        "SubscriberID": subscriber_id,
        "RechargedAtUtc": moment(at_utc),
        "AmountVND": Decimal(amount),
        "SourceCode": code,
    }


def port_out(number: int, subscriber_id: int, on: str) -> Row:
    return {"PortOutID": number, "SubscriberID": subscriber_id, "PortOutDate": day(on)}


CHURN_DAYS = {"jun_2026": ("2026-06-01", "2026-06-30"), "feb_2026": ("2026-02-01", "2026-02-28")}


def churn_estate(
    subscribers: list[Row], recharges: list[Row], port_outs: list[Row] | None = None
) -> Estate:
    """`SubscriberDaily` comes along, so this works whether or not the answer reads it."""
    gone = port_outs or []
    on = [day(text) for pair in CHURN_DAYS.values() for text in pair]
    daily = [row for each in on for row in daily_rows(subscribers, recharges, gone, each)]
    return Estate(
        tables={
            "BssDB": {
                "Subscriber": subscribers,
                "Recharge": recharges,
                "PortOut": gone,
                "SubscriberDaily": daily,
            }
        }
    )


def churn(estate: Estate, case: str, off: set[str] | None = None) -> dict[str, tuple[Any, ...]]:
    return {
        row["SubscriptionType"]: (row["ActiveAtStart"], row["ChurnedCount"], row["ChurnRate"])
        for row in oracle(estate, "TEL-002", case, off=off or set()).dicts()
    }


@pytest.mark.parametrize(
    ("case", "recharges", "port", "counted", "churned"),
    [
        # 2026-06-01 minus 89 days is 2026-03-04. Nothing after it: churned in June.
        ("jun_2026", ["2026-03-04T05:00"], None, 1, 1),
        ("jun_2026", ["2026-03-03T05:00"], None, 0, 0),  # exactly 90 days: not active at start
        ("jun_2026", ["2026-03-03T17:00"], None, 1, 1),  # already 4 March in UTC+7
        ("jun_2026", ["2026-03-03T16:59:59"], None, 0, 0),
        # 2026-06-30 minus 90 days is 2026-04-01.
        ("jun_2026", ["2026-04-01T05:00"], None, 1, 1),
        ("jun_2026", ["2026-04-02T05:00"], None, 1, 0),
        ("jun_2026", ["2026-04-01T17:00"], None, 1, 0),  # 2 April in UTC+7
        ("jun_2026", ["2026-03-10T05:00", "2026-06-30T05:00"], None, 1, 0),
        ("jun_2026", ["2026-03-10T05:00", "2026-06-30T17:00"], None, 1, 1),  # 1 July in UTC+7
        ("jun_2026", ["2026-03-03T05:00", "2026-06-10T05:00"], None, 0, 0),  # back, but too late
        ("jun_2026", ["2026-06-01T05:00"], None, 1, 0),
        ("jun_2026", ["2026-06-02T05:00"], None, 0, 0),
        ("jun_2026", [], None, 0, 0),
        # Port-outs, all with a fresh recharge.
        ("jun_2026", ["2026-05-20T05:00"], "2026-05-31", 0, 0),
        ("jun_2026", ["2026-05-20T05:00"], "2026-06-01", 0, 0),
        ("jun_2026", ["2026-05-20T05:00"], "2026-06-02", 1, 1),
        ("jun_2026", ["2026-05-20T05:00"], "2026-06-30", 1, 1),
        ("jun_2026", ["2026-05-20T05:00"], "2026-07-01", 1, 0),
        # 2026-02-28 minus 90 days is 2025-11-30, 2026-02-01 minus 90 days is 2025-11-03.
        ("feb_2026", ["2025-11-03T05:00"], None, 0, 0),
        ("feb_2026", ["2025-11-04T05:00"], None, 1, 1),
        ("feb_2026", ["2025-11-30T05:00"], None, 1, 1),
        ("feb_2026", ["2025-12-01T05:00"], None, 1, 0),
    ],
)
def test_tel_002_bounds_of_active_and_churned(
    case: str, recharges: list[str], port: str | None, counted: int, churned: int
) -> None:
    estate = churn_estate(
        # The second one recharged on the first day of the month. It keeps the type in the result.
        [subscriber(1), subscriber(2)],
        [
            recharge(99, 2, f"{CHURN_DAYS[case][0]}T05:00"),
            *(recharge(number, 1, at) for number, at in enumerate(recharges, 1)),
        ],
        [port_out(1, 1, port)] if port else [],
    )
    active, gone, _ = churn(estate, case)["PREPAID"]
    assert (active - 1, gone) == (counted, churned)


def test_tel_002_rate_by_subscription_type() -> None:
    estate = churn_estate(
        [
            *(subscriber(number) for number in (1, 2, 3)),
            subscriber(4, kind="POSTPAID"),
            subscriber(5, activated="2026-06-02"),
        ],
        [recharge(n, n, at) for n, at in [(1, "2026-06-01T01:00"), (2, "2026-04-01T01:00")]]
        + [recharge(3, 3, "2026-03-20T01:00"), recharge(5, 5, "2026-06-03T01:00")],
    )
    assert churn(estate, "jun_2026") == {
        "PREPAID": (3, 2, Decimal("0.6667")),
        "POSTPAID": (0, 0, None),  # never recharged: no denominator
    }
    assert {row["MonthEnd"] for row in oracle(estate, "TEL-002", "jun_2026").dicts()} == {
        day("2026-06-30")
    }


def test_tel_002_port_outs_are_churn_only_because_of_the_etl_procedure() -> None:
    estate = churn_estate(
        [subscriber(1)], [recharge(1, 1, "2026-05-20T05:00")], [port_out(1, 1, "2026-06-15")]
    )
    assert churn(estate, "jun_2026")["PREPAID"] == (1, 1, 1)
    assert churn(estate, "jun_2026", off={"port_outs"})["PREPAID"] == (1, 0, 0)


# --- TEL-003 ------------------------------------------------------------------------------------


def recharge_estate() -> Estate:
    return Estate(
        tables={
            "BssDB": {
                "RechargeChannel": [
                    {"SourceCode": "APP1", "ChannelName": "APP"},
                    {"SourceCode": "APP2", "ChannelName": "APP"},
                ],
                "Recharge": [
                    recharge(1, 1, "2026-05-31T16:59:59", "1", "APP1"),  # 31 May in UTC+7
                    recharge(2, 1, "2026-05-31T17:00:00", "10", "APP1"),  # 1 June 00:00
                    recharge(3, 1, "2026-05-31T17:59:59", "100", "APP2"),
                    recharge(4, 1, "2026-06-01T16:59:59", "1000", "APP1"),  # 1 June 23:59:59
                    recharge(5, 1, "2026-06-01T17:00:00", "10000", "APP1"),  # 2 June
                    recharge(6, 1, "2026-06-01T03:00:00", "5", "UNKNOWN_CODE"),
                ],
            }
        }
    )


def test_tel_003_counts_by_utc_hour_and_sends_unmapped_codes_to_other() -> None:
    assert oracle(recharge_estate(), "TEL-003", "first_of_june").rows == (
        (moment("2026-05-31T17:00"), "APP", 2, 110),
        (moment("2026-06-01T03:00"), "OTHER", 1, 5),
        (moment("2026-06-01T16:00"), "APP", 1, 1000),
    )


def test_tel_003_reports_local_days() -> None:
    table = report(recharge_estate(), "TEL-003", "first_of_june")
    found = {tuple(row[name] for name in ("RechargeDate", "Channel")): row for row in table.dicts()}
    assert {key: (r["RechargeCount"], r["AmountVND"]) for key, r in found.items()} == {
        (day("2026-06-01"), "APP"): (3, 1110),
        (day("2026-06-01"), "OTHER"): (1, 5),
    }
    whole = report(recharge_estate(), "TEL-003", "h1_2026").dicts()
    assert {row["RechargeDate"].isoformat(): row["AmountVND"] for row in whole[:1]} == {
        "2026-05-31": 1
    }
    assert len(whole) == 4


# --- small estates: MktDB -----------------------------------------------------------------------

CONVERTED = moment("2026-06-15T12:00:00")


def campaign(number: int, status: str = "ACTIVE", channel: str = "SEARCH") -> Row:
    return {
        "CampaignID": number,
        "CampaignCode": f"C{number}",
        "CampaignName": f"Campaign {number}",
        "ChannelCode": channel,
        "StatusCode": status,
    }


def spend(on: str, campaign_id: int, usd: str) -> Row:
    return {
        "SpendDate": day(on),
        "CampaignID": campaign_id,
        "SpendUSD": Decimal(usd),
        "Impressions": 1,
        "Clicks": 1,
    }


def touch(number: int, at: dt.datetime, campaign_id: int | None, channel: str = "SEARCH") -> Row:
    return {
        "TouchpointID": number,
        "VisitorID": 1,
        "CampaignID": campaign_id,
        "ChannelCode": channel if campaign_id else "DIRECT",
        "TouchedAt": at,
    }


def conversion(
    number: int, at: dt.datetime = CONVERTED, revenue: str = "100", order_id: str = "O1"
) -> Row:
    return {
        "ConversionID": number,
        "OrderID": order_id,
        "VisitorID": 1,
        "ConvertedAt": at,
        "RevenueVND": Decimal(revenue),
    }


def rate(on: str, value: str, currency: str = "USD") -> Row:
    return {"RateDate": day(on), "CurrencyCode": currency, "RateVND": Decimal(value)}


def marketing(**tables: list[Row]) -> Estate:
    rates = [rate(f"2026-{month:02}-01", "25000") for month in range(1, 7)]
    return Estate(tables={"MktDB": {"FxRateDaily": rates, **tables}})


def revenue_by_campaign(estate: Estate, case: str = "jun_2026") -> dict[str, Decimal]:
    rows = oracle(estate, "MKT-001", case).dicts()
    return {row["CampaignCode"]: row["RevenueVND"] for row in rows if row["RevenueVND"]}


# --- MKT-001 ------------------------------------------------------------------------------------


def ago(**parts: int) -> dt.datetime:
    return CONVERTED - dt.timedelta(**parts)


@pytest.mark.parametrize(
    ("touches", "winner"),
    [
        ([touch(1, ago(days=7), 1)], "C1"),
        ([touch(1, ago(days=7, seconds=1), 1)], None),
        ([touch(1, CONVERTED, 1)], "C1"),
        ([touch(1, CONVERTED + ONE_SECOND, 1)], None),
        ([touch(1, ago(days=1), 1), touch(2, ago(days=2), 2)], "C1"),  # the last, not the first
        ([touch(1, ago(days=1), 2), touch(2, ago(days=1), 1)], "C1"),  # same time: highest id
        ([touch(2, ago(days=1), 2), touch(1, ago(days=1), 1)], "C2"),
        ([touch(1, ago(days=3), 1), touch(2, ago(days=1), None)], "C1"),  # a direct visit later
        ([touch(1, ago(days=1), None)], None),
        ([touch(1, ago(days=1), 3)], "C3"),  # a paused campaign still earns
        ([], None),
    ],
)
def test_mkt_001_last_touch_with_a_campaign_within_7_days(
    touches: list[Row], winner: str | None
) -> None:
    estate = marketing(
        Campaign=[campaign(1), campaign(2), campaign(3, "PAUSED")],
        Touchpoint=touches,
        Conversion=[conversion(1)],
    )
    assert revenue_by_campaign(estate) == ({winner: 100} if winner else {})


def test_mkt_001_other_visitors_do_not_count() -> None:
    estate = marketing(
        Campaign=[campaign(1)],
        Touchpoint=[{**touch(1, ago(days=1), 1), "VisitorID": 2}],
        Conversion=[conversion(1)],
    )
    assert revenue_by_campaign(estate) == {}


def test_mkt_001_takes_the_month_of_the_conversion_and_counts_duplicates_once() -> None:
    moments = ["2026-05-31T23:59:59", "2026-06-01", "2026-06-30T23:59:59", "2026-07-01"]
    estate = marketing(
        Campaign=[campaign(1)],
        Touchpoint=[
            touch(1, moment("2026-05-30"), 1),  # also wins the conversion of 1 June
            touch(2, moment("2026-06-29"), 1),
        ],
        Conversion=[
            *(
                conversion(number, moment(at), str(10**number), f"O{number}")
                for number, at in enumerate(moments, 1)
            ),
            conversion(12, moment(moments[1]), "100", "O2"),
        ],
    )
    assert revenue_by_campaign(estate) == {"C1": 1100}


def test_mkt_001_lists_every_campaign_but_drafts() -> None:
    estate = marketing(
        Campaign=[
            campaign(1),
            campaign(2, "PAUSED"),
            campaign(3, "ENDED"),
            campaign(4, "DRAFT"),
        ],
        AdSpendDaily=[
            spend("2026-05-31", 1, "1"),
            spend("2026-06-01", 1, "10.25"),
            spend("2026-06-30", 1, "100"),
            spend("2026-07-01", 1, "1000"),
            spend("2026-06-10", 2, "5"),
            spend("2026-06-10", 4, "7"),
        ],
    )
    rows = oracle(estate, "MKT-001", "jun_2026").dicts()
    assert {r["CampaignCode"]: (r["StatusCode"], r["SpendUSD"]) for r in rows} == {
        "C1": ("ACTIVE", Decimal("110.25")),
        "C2": ("PAUSED", 5),
        "C3": ("ENDED", 0),
    }
    assert {row["SpendMonth"] for row in rows} == {"2026-06"}
    assert all(row["RevenueVND"] == 0 for row in rows)


def test_mkt_001_converts_with_the_rate_of_the_first_day() -> None:
    estate = marketing(
        Campaign=[campaign(1), campaign(2)],
        AdSpendDaily=[spend("2026-06-20", 1, "10")],
        Touchpoint=[touch(1, ago(days=1), 1)],
        Conversion=[conversion(1, revenue="500000")],
        FxRateDaily=[
            rate("2026-06-01", "90000", "EUR"),
            rate("2026-05-31", "1"),
            rate("2026-06-01", "25000"),
            rate("2026-06-20", "40000"),
            rate("2026-06-30", "50000"),
        ],
    )
    rows = {row["CampaignCode"]: row for row in report(estate, "MKT-001", "jun_2026").dicts()}
    assert (rows["C1"]["SpendVND"], rows["C1"]["ROAS"]) == (250000, 2)
    assert (rows["C2"]["SpendVND"], rows["C2"]["ROAS"]) == (0, None)  # nothing to divide by


# --- MKT-002 ------------------------------------------------------------------------------------


def channel_of(touches: list[Row]) -> str:
    estate = marketing(
        Campaign=[campaign(1), campaign(2, channel="SOCIAL")],
        Touchpoint=touches,
        Conversion=[conversion(1)],
    )
    (row,) = oracle(estate, "MKT-002", "h1_2026").dicts()
    return str(row["Channel"])


@pytest.mark.parametrize(
    ("touches", "channel"),
    [
        ([touch(1, ago(days=30), 1)], "SEARCH"),
        ([touch(1, ago(days=30, seconds=1), 1)], "UNKNOWN"),
        ([touch(1, CONVERTED, 1)], "SEARCH"),
        ([touch(1, CONVERTED + ONE_SECOND, 1)], "UNKNOWN"),
        ([], "UNKNOWN"),
        ([touch(1, ago(days=2), None)], "DIRECT"),
        ([touch(1, ago(days=30), None)], "DIRECT"),
        ([touch(1, ago(days=9), 1), touch(2, ago(days=1), None)], "SEARCH"),
        ([touch(1, ago(days=31), 1), touch(2, ago(days=1), None)], "DIRECT"),
        ([touch(1, ago(days=9), 1), touch(2, ago(days=8), 2, "SOCIAL")], "SOCIAL"),
        ([touch(2, ago(days=9), 1), touch(1, ago(days=9), 2, "SOCIAL")], "SEARCH"),
    ],
)
def test_mkt_002_last_channel_within_30_days_and_direct_only_if_sole(
    touches: list[Row], channel: str
) -> None:
    assert channel_of(touches) == channel


def test_mkt_002_keeps_duplicates_in_sql_and_removes_them_in_the_workbook() -> None:
    estate = marketing(
        Conversion=[
            conversion(1, moment("2026-02-01"), "100", "O1"),
            conversion(2, moment("2026-02-01T00:00:05"), "100", "O1"),
            conversion(3, moment("2026-02-28T23:59:59"), "100", "O2"),
            conversion(4, moment("2026-03-01"), "100", "O3"),
        ]
    )
    assert oracle(estate, "MKT-002", "feb_boundary").rows == (
        ("O1", day("2026-02-01"), "UNKNOWN", 100),
        ("O1", day("2026-02-01"), "UNKNOWN", 100),
        ("O2", day("2026-02-28"), "UNKNOWN", 100),
    )
    assert report(estate, "MKT-002", "feb_boundary").dicts() == [
        {"Channel": "UNKNOWN", "OrderCount": 2, "RevenueVND": 200}
    ]
