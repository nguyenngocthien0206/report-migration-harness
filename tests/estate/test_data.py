"""The rows of the demo estate: repeatable, consistent, fake, and rich enough for every rule.

Problem `legacy-estate`: data of the estate (SPEC 15.6). A quirk that no row exercises is not
really in the estate, so each rule of `demo/README.md` has its situations listed here.
"""

from __future__ import annotations

import datetime as dt
import functools
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
from typing import Any

import pytest
from estate_support import ROOT, UTC_PLUS_7, Row, built, daily_rows, days, readme_tables
from ruamel.yaml import YAML

from estate.catalog import AS_OF, FIRST_DAY, LAST_DAY
from estate.data import build
from estate.expected import oracle

DATABASE_OF = {table: database for database, table in readme_tables()}
MONTH_ENDS = [dt.date(2025, 12, 31)] + [
    dt.date(2026, month + 1, 1) - dt.timedelta(days=1) for month in range(1, 7)
]


def rows(table: str) -> list[Row]:
    return built().rows(DATABASE_OF[table], table)


def by_id(table: str, key: str) -> dict[Any, Row]:
    return {row[key]: row for row in rows(table)}


def local_day(row: Row) -> dt.date:
    return (row["RechargedAtUtc"] + UTC_PLUS_7).date()  # type: ignore[no-any-return]


# --- same seed, same estate ---------------------------------------------------------------------


def test_same_seed_gives_the_same_estate() -> None:
    assert build(scale=1, seed=7).tables == build(scale=1, seed=7).tables
    assert build(scale=1).tables == built().tables


def test_another_seed_gives_another_estate() -> None:
    first, second = build(scale=1, seed=7), build(scale=1, seed=8)
    for database in first.tables:
        assert first.tables[database] != second.tables[database], database


# --- shape --------------------------------------------------------------------------------------


def test_tables_are_those_of_the_readme() -> None:
    found = {(database, table) for database, tables in built().tables.items() for table in tables}
    assert found == set(readme_tables())
    assert all(rows(table) for _, table in found), "a table is empty"


@pytest.mark.parametrize(("database", "table"), sorted(readme_tables()))
def test_rows_have_the_columns_and_types_of_the_readme(database: str, table: str) -> None:
    columns = readme_tables()[database, table]
    names = [name for name, _, _ in columns]
    for row in built().rows(database, table):
        assert list(row) == names, row
        for name, sql_type, nullable in columns:
            value = row[name]
            assert fits(value, sql_type) if value is not None else nullable, (name, value, sql_type)


def fits(value: object, sql_type: str) -> bool:
    """Whether a value reaches a column of this type unchanged."""
    kind, _, arguments = sql_type.rstrip(")").partition("(")
    sizes = [int(size) for size in arguments.split(",") if size]
    match kind:
        case "int":
            return type(value) is int and abs(value) < 2**31
        case "bit":
            return value in (0, 1)
        case "decimal":
            assert isinstance(value, Decimal)
            return value == round(value, sizes[1]) and abs(value) < 10 ** (sizes[0] - sizes[1])
        case "char" | "varchar" | "nvarchar":
            return isinstance(value, str) and len(value) <= sizes[0]
        case "date":
            return type(value) is dt.date
        case "datetime2":
            assert isinstance(value, dt.datetime)
            return value.tzinfo is None and value.microsecond % 10 ** (6 - sizes[0]) == 0
        case "datetime":  # SQL Server rounds it to steps of .000, .003 and .007 seconds
            assert isinstance(value, dt.datetime)
            return value.tzinfo is None and value.microsecond % 10_000 in (0, 3_000, 7_000)
    raise AssertionError(f"type {sql_type} of the README is not covered by this test")


KEYS = {
    "SalesOrder": ["OrderID"],
    "SalesOrderLine": ["OrderID", "LineNumber"],
    "SalesReturn": ["ReturnID"],
    "Product": ["ProductID"],
    "Store": ["StoreID"],
    "InventorySnapshot": ["SnapshotDate", "StoreID", "ProductID"],
    "Customer": ["CustomerID"],
    "Subscriber": ["SubscriberID"],
    "UsageDaily": ["UsageDate", "SubscriberID"],
    "Recharge": ["RechargeID"],
    "RechargeChannel": ["SourceCode"],
    "PortOut": ["PortOutID"],
    "SubscriberDaily": ["SnapshotDate", "SubscriberID"],
    "Campaign": ["CampaignID"],
    "AdSpendDaily": ["SpendDate", "CampaignID"],
    "Touchpoint": ["TouchpointID"],
    "Conversion": ["ConversionID"],
    "FxRateDaily": ["RateDate", "CurrencyCode"],
}
BUSINESS_KEYS = {
    "Product": "ProductCode",
    "Store": "StoreCode",
    "Subscriber": "Msisdn",
    "PortOut": "SubscriberID",
    "Campaign": "CampaignCode",
}


def test_every_table_has_a_key_in_this_test() -> None:
    assert set(KEYS) == set(DATABASE_OF)


@pytest.mark.parametrize("table", sorted(KEYS))
def test_keys_are_unique(table: str) -> None:
    repeated = Counter(tuple(row[column] for column in KEYS[table]) for row in rows(table))
    assert max(repeated.values()) == 1, repeated.most_common(1)
    if table in BUSINESS_KEYS:
        assert len({row[BUSINESS_KEYS[table]] for row in rows(table)}) == len(rows(table))


@pytest.mark.parametrize(
    ("table", "columns", "parent"),
    [
        ("SalesOrder", ["CustomerID"], "Customer"),
        ("SalesOrderLine", ["OrderID"], "SalesOrder"),
        ("SalesOrderLine", ["ProductID"], "Product"),
        ("SalesOrderLine", ["StoreID"], "Store"),
        ("SalesReturn", ["OrderID", "LineNumber"], "SalesOrderLine"),
        ("InventorySnapshot", ["StoreID"], "Store"),
        ("InventorySnapshot", ["ProductID"], "Product"),
        ("UsageDaily", ["SubscriberID"], "Subscriber"),
        ("Recharge", ["SubscriberID"], "Subscriber"),
        ("PortOut", ["SubscriberID"], "Subscriber"),
        ("SubscriberDaily", ["SubscriberID"], "Subscriber"),
        ("AdSpendDaily", ["CampaignID"], "Campaign"),
        ("Touchpoint", ["CampaignID"], "Campaign"),
    ],
)
def test_foreign_keys_resolve(table: str, columns: list[str], parent: str) -> None:
    known = {tuple(row[column] for column in columns) for row in rows(parent)}
    used = {tuple(row[column] for column in columns) for row in rows(table)}
    assert {key for key in used if None not in key} <= known


# --- time ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("table", "column", "first"),
    [
        ("SalesOrder", "OrderDate", FIRST_DAY),
        ("SalesReturn", "ReturnDate", FIRST_DAY),
        ("UsageDaily", "UsageDate", FIRST_DAY),
        ("AdSpendDaily", "SpendDate", FIRST_DAY),
        ("Conversion", "ConvertedAt", FIRST_DAY),
        ("SubscriberDaily", "SnapshotDate", FIRST_DAY),
        ("InventorySnapshot", "SnapshotDate", dt.date(2025, 12, 31)),
    ],
)
def test_business_data_stays_in_its_range(table: str, column: str, first: dt.date) -> None:
    found = [row[column] for row in rows(table)]
    dates = {value.date() if isinstance(value, dt.datetime) else value for value in found}
    assert first <= min(dates)
    assert max(dates) <= LAST_DAY
    assert {date.month for date in dates if date.year == 2026} == set(range(1, 7))


def test_recharges_start_in_october_and_end_with_june_in_local_time() -> None:
    local_days = {local_day(row) for row in rows("Recharge")}
    assert min(local_days) >= dt.date(2025, 10, 1)
    assert min(local_days).strftime("%Y-%m") == "2025-10"
    assert max(local_days) <= LAST_DAY


def test_snapshots_are_taken_on_the_last_day_of_every_month() -> None:
    assert sorted({row["SnapshotDate"] for row in rows("InventorySnapshot")}) == MONTH_ENDS


def test_subscriber_daily_has_every_night() -> None:
    assert {row["SnapshotDate"] for row in rows("SubscriberDaily")} == set(
        days(FIRST_DAY, LAST_DAY)
    )


def test_usd_has_a_rate_on_the_first_day_of_every_month() -> None:
    dates = {row["RateDate"] for row in rows("FxRateDaily") if row["CurrencyCode"] == "USD"}
    assert {dt.date(2026, month, 1) for month in range(1, 7)} <= dates


def test_orders_are_modified_after_they_are_placed_and_before_the_freeze() -> None:
    for row in rows("SalesOrder"):
        assert row["OrderDate"] <= row["ModifiedAt"]
        assert row["ModifiedAt"].date() <= AS_OF


# --- consistency --------------------------------------------------------------------------------


def test_order_amount_is_the_sum_of_its_lines() -> None:
    totals: defaultdict[int, Decimal] = defaultdict(Decimal)
    for line in rows("SalesOrderLine"):
        totals[line["OrderID"]] += line["LineAmountVND"]
    assert totals == {row["OrderID"]: row["AmountVND"] for row in rows("SalesOrder")}


def test_returns_never_exceed_the_line_they_belong_to() -> None:
    orders = by_id("SalesOrder", "OrderID")
    lines = {(row["OrderID"], row["LineNumber"]): row for row in rows("SalesOrderLine")}
    quantity: Counter[tuple[int, int]] = Counter()
    refund: defaultdict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for row in rows("SalesReturn"):
        key = (row["OrderID"], row["LineNumber"])
        assert row["ReturnDate"] >= orders[row["OrderID"]]["OrderDate"], row
        assert row["Quantity"] > 0
        quantity[key] += row["Quantity"]
        refund[key] += row["RefundAmountVND"]
    for key, line in lines.items():
        assert quantity[key] <= line["Quantity"], key
        assert refund[key] <= line["LineAmountVND"], key


@pytest.mark.parametrize(
    "on", [FIRST_DAY, *(dt.date(2026, m, d) for m, d in [(2, 1), (2, 28), (6, 1), (6, 30)])]
)
def test_subscriber_daily_follows_the_rule_of_its_etl_procedure(on: dt.date) -> None:
    expected = daily_rows(rows("Subscriber"), rows("Recharge"), rows("PortOut"), on)
    found = [row for row in rows("SubscriberDaily") if row["SnapshotDate"] == on]
    key = KEYS["SubscriberDaily"][1]
    assert sorted(found, key=lambda row: row[key]) == sorted(expected, key=lambda row: row[key])


# --- RET-001 fits the examples of the spec ------------------------------------------------------


def test_ret_001_has_18_rows() -> None:
    table = oracle(built(), "RET-001", "h1_2026")
    months = [f"2026-{month:02}" for month in range(1, 7)]
    expected = {(month, region) for month in months for region in ("DN", "HCM", "HN")}
    assert {(row["ReportMonth"], row["Region"]) for row in table.dicts()} == expected
    assert len(table.rows) == 18


def test_february_revenue_is_the_control_figure_of_finance() -> None:
    path = ROOT / "docs" / "examples" / "control-figure.yaml"
    figures = YAML(typ="safe").load(path.read_text(encoding="utf-8"))["figures"]
    expected = {figure["grain"]["region"]: figure["value"] for figure in figures}
    table = oracle(built(), "RET-001", "feb_boundary")
    found = {
        row["Region"]: int(row["NetRevenueRaw"].quantize(Decimal(1), ROUND_HALF_UP))
        for row in table.dicts()
    }
    assert found == expected


# --- fake identities ----------------------------------------------------------------------------


def test_mail_addresses_cannot_reach_anyone() -> None:
    assert all(re.fullmatch(r"[\w.+-]+@example\.com", row["Email"]) for row in rows("Customer"))


def test_phone_numbers_cannot_be_dialled() -> None:
    assert all(re.fullmatch(r"8400\d{7}", row["Msisdn"]) for row in rows("Subscriber"))


def test_no_other_text_looks_like_a_mail_address_or_a_phone_number() -> None:
    for table in DATABASE_OF:
        for row in rows(table):
            for name, value in row.items():
                if isinstance(value, str) and name not in {"Email", "Msisdn"}:
                    assert "@" not in value, (table, name, value)
                    assert not re.search(r"(\+84|\b0)\d{8,}", value), (table, name, value)


# --- situations that make each rule matter ------------------------------------------------------


def live_orders() -> dict[int, Row]:
    orders = by_id("SalesOrder", "OrderID")
    return {k: o for k, o in orders.items() if o["Status"] != "C" and not o["IsDeleted"]}


def orders_with(status: str, deleted: int) -> bool:
    """Also in February, the month of the boundary case."""
    found = [r for r in rows("SalesOrder") if (r["Status"], r["IsDeleted"]) == (status, deleted)]
    return any(row["OrderDate"].month == 2 for row in found)


def returned_in_a_later_month() -> bool:
    live = live_orders()
    return any(
        row["OrderID"] in live
        and row["ReturnDate"].month > live[row["OrderID"]]["OrderDate"].month
        and row["ReturnDate"].month == 3
        for row in rows("SalesReturn")
    )


def returned_from_an_order_that_does_not_count() -> bool:
    live = live_orders()
    return any(row["OrderID"] not in live for row in rows("SalesReturn"))


def tied_products() -> bool:
    tops = [oracle(built(), "RET-002", case).dicts() for case in ("q2_2026", "mar_2026")]
    return any(
        left["RevenueNetVND"] == right["RevenueNetVND"]
        for top in tops
        for left, right in pairwise(top)
    )


def gift_in_the_top() -> bool:
    return any(r["CategoryCode"] == "GIFT" for r in oracle(built(), "RET-002", "q2_2026").dicts())


def order_on_the_last_day_after_midnight() -> bool:
    """`OrderDate <= @ToDate` would lose these."""
    live = live_orders().values()
    ends = {dt.date(2026, 3, 31), dt.date(2026, 6, 30)}
    found = {o["OrderDate"].date() for o in live if o["OrderDate"].time() > dt.time()}
    return ends <= found


def closed_and_open_stores() -> bool:
    status = [r["StoreStatus"] for r in oracle(built(), "RET-003", "2026q2").dicts()]
    return {"OPEN", "CLOSED"} == set(status)


def inventory_moves_within_a_quarter() -> bool:
    value: defaultdict[tuple[int, dt.date], Decimal] = defaultdict(Decimal)
    for row in rows("InventorySnapshot"):
        value[row["StoreID"], row["SnapshotDate"]] += row["QuantityOnHand"] * row["UnitCostVND"]
    stores = {store for store, _ in value}
    return all(value[s, MONTH_ENDS[0]] != value[s, MONTH_ENDS[3]] for s in stores)


def ported_out_in(month: int) -> bool:
    """With a fresh recharge, so that only the port-out makes the subscriber churn."""
    last: dict[int, dt.date] = {}
    for row in rows("Recharge"):
        last[row["SubscriberID"]] = max(last.get(row["SubscriberID"], dt.date.min), local_day(row))
    end = MONTH_ENDS[month]
    return any(
        row["PortOutDate"].month == month
        and row["PortOutDate"].day > 1
        and (end - last.get(row["SubscriberID"], dt.date.min)).days < 90
        for row in rows("PortOut")
    )


def silent_for_90_days() -> bool:
    end = dt.date(2026, 6, 30)
    return any(
        row["SnapshotDate"] == end
        and row["IsActive"]
        and row["LastRechargeDate"]
        and (end - row["LastRechargeDate"]).days >= 90
        for row in rows("SubscriberDaily")
    )


def subscriber_without_recharge() -> bool:
    used = {row["SubscriberID"] for row in rows("Recharge")}
    return any(row["SubscriberID"] not in used for row in rows("Subscriber"))


def not_every_subscriber_is_active_every_day() -> bool:
    return len(rows("UsageDaily")) < len(rows("Subscriber")) * len(days(FIRST_DAY, LAST_DAY))


def unmapped_source_code() -> bool:
    known = {row["SourceCode"] for row in rows("RechargeChannel")}
    return any(
        row["SourceCode"] not in known and local_day(row) >= FIRST_DAY for row in rows("Recharge")
    )


def recharge_after_local_midnight() -> bool:
    """Between 17:00 and 24:00 UTC the business day is already the next one."""
    evening = dt.datetime(2026, 5, 31, 17)
    return any(
        evening <= row["RechargedAtUtc"] < evening + UTC_PLUS_7 for row in rows("Recharge")
    ) and any(row["RechargedAtUtc"].hour < 17 for row in rows("Recharge"))


def spend_by_status(status: str, month: int) -> Decimal:
    campaigns = by_id("Campaign", "CampaignID")
    return sum(
        (
            row["SpendUSD"]
            for row in rows("AdSpendDaily")
            if campaigns[row["CampaignID"]]["StatusCode"] == status
            and row["SpendDate"].month == month
        ),
        Decimal(),
    )


def campaign_without_spend() -> bool:
    return any(r["SpendUSD"] == 0 for r in oracle(built(), "MKT-001", "jun_2026").dicts())


def rate_moves_within_the_month() -> bool:
    june = {
        row["RateVND"]
        for row in rows("FxRateDaily")
        if row["CurrencyCode"] == "USD" and row["RateDate"].month == 6
    }
    return len(june) > 1


def duplicate_conversions() -> bool:
    """Same order, date, visitor and revenue, but another ConversionID."""
    seen = Counter(
        (r["OrderID"], r["ConvertedAt"].date(), r["VisitorID"], r["RevenueVND"])
        for r in rows("Conversion")
    )
    orders = Counter(row["OrderID"] for row in rows("Conversion"))
    return max(seen.values()) > 1 and len(seen) == len(orders)


def touches_before(conversion: Row, window: int) -> list[Row]:
    """Touchpoints of the visitor in the days before a conversion, the last one at the end."""
    end = conversion["ConvertedAt"]
    found = [
        touch
        for touch in touches_by_visitor().get(conversion["VisitorID"], [])
        if end - dt.timedelta(days=window) <= touch["TouchedAt"] <= end
    ]
    return sorted(found, key=lambda touch: (touch["TouchedAt"], touch["TouchpointID"]))


@functools.cache
def touches_by_visitor() -> dict[int, list[Row]]:
    grouped: defaultdict[int, list[Row]] = defaultdict(list)
    for row in rows("Touchpoint"):
        grouped[row["VisitorID"]].append(row)
    return dict(grouped)


def any_conversion(matches: Callable[[list[str]], bool]) -> bool:
    """Whether the channels in the 30 days before some conversion match."""
    return any(
        matches([touch["ChannelCode"] for touch in touches_before(conversion, 30)])
        for conversion in rows("Conversion")
    )


def several_campaigns_before_one_conversion() -> bool:
    return any(
        len({t["CampaignID"] for t in touches_before(c, 7) if t["CampaignID"] is not None}) > 1
        for c in rows("Conversion")
        if c["ConvertedAt"].month == 6
    )


def touch_only_before_the_window(near: int, far: int) -> bool:
    return any(
        touches_before(c, far) and not touches_before(c, near)
        for c in rows("Conversion")
        if c["ConvertedAt"].month in (2, 6)
    )


def touch_and_conversion_in_different_months() -> bool:
    return any(
        (found := [t for t in touches_before(c, 7) if t["CampaignID"] is not None])
        and found[-1]["TouchedAt"].month < c["ConvertedAt"].month
        for c in rows("Conversion")
    )


SITUATIONS: dict[str, Callable[[], bool]] = {
    "RET-001 pending orders": lambda: orders_with("P", 0),
    "RET-001 cancelled orders": lambda: orders_with("C", 0),
    "RET-001 deleted orders that are not cancelled": lambda: orders_with("F", 1),
    "RET-002 a return in a later month than its sale": returned_in_a_later_month,
    "RET-002 a return of a cancelled or deleted order": returned_from_an_order_that_does_not_count,
    "RET-002 tied products": tied_products,
    "RET-002 gifts among the top products": gift_in_the_top,
    "RET-002 an order during the last day of a range": order_on_the_last_day_after_midnight,
    "RET-003 closed and open stores": closed_and_open_stores,
    "RET-003 inventory that moves within a quarter": inventory_moves_within_a_quarter,
    "TEL-001 days without usage": not_every_subscriber_is_active_every_day,
    "TEL-002 ported out in June": lambda: ported_out_in(6),
    "TEL-002 ported out in February": lambda: ported_out_in(2),
    "TEL-002 silent for 90 days": silent_for_90_days,
    "TEL-002 a subscriber without any recharge": subscriber_without_recharge,
    "TEL-003 an unmapped source code": unmapped_source_code,
    "TEL-003 a recharge between 17:00 and 24:00 UTC": recharge_after_local_midnight,
    "MKT-001 a paused campaign with spend": lambda: spend_by_status("PAUSED", 6) > 0,
    "MKT-001 a campaign without spend": campaign_without_spend,
    "MKT-001 a rate that moves within the month": rate_moves_within_the_month,
    "MKT-001 several campaigns before one conversion": several_campaigns_before_one_conversion,
    "MKT-001 a touch older than 7 days": lambda: touch_only_before_the_window(7, 30),
    "MKT-001 a touch in the month before": touch_and_conversion_in_different_months,
    "MKT-002 duplicate conversions": duplicate_conversions,
    "MKT-002 a direct visit after another channel": lambda: any_conversion(
        lambda channels: channels[-1:] == ["DIRECT"] and set(channels) != {"DIRECT"}
    ),
    "MKT-002 only direct visits": lambda: any_conversion(lambda found: set(found) == {"DIRECT"}),
    "MKT-002 no touchpoint at all": lambda: any_conversion(lambda found: not found),
    "MKT-002 a touch older than 30 days": lambda: touch_only_before_the_window(30, 180),
}


@pytest.mark.parametrize("situation", SITUATIONS)
def test_the_estate_holds_the_situations_of_each_rule(situation: str) -> None:
    assert SITUATIONS[situation](), f"no row shows: {situation}"


def test_campaigns_have_every_status() -> None:
    found = {row["StatusCode"] for row in rows("Campaign")}
    assert found == {"ACTIVE", "PAUSED", "ENDED", "DRAFT"}


def test_direct_visits_have_no_campaign() -> None:
    for row in rows("Touchpoint"):
        assert (row["ChannelCode"] == "DIRECT") <= (row["CampaignID"] is None), row
