"""`harness verify MKT-002` is green at the root, with committed evidence (`marketing-pack`).

Orders by channel. The view returns an order twice when the tag fired twice and the macro `XoaTrung`
removes the second row, so parity compares the orders after `deduplicate`. The daily mart has no
parity case at all: here it is compared with the demo estate and with the pivot of the workbook.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal

import pytest
from built_support import Row, assert_no_visitor_after_staging, assert_same_rows, built_rows
from estate_support import built
from marketing_answers import channel_rows, order_rows, touch_rows
from root_migrations import MKT_002, golden_file
from root_support import Fresh, RootChecks, manifest_of
from verify_support import TRANSFORM_BINDINGS

DAILY = "mart.marketing.channel_conversions_daily"
ORDERS = ("order_id", "conversion_date", "channel", "revenue")
DAYS = ("conversion_date", "channel", "order_count", "revenue")
TOUCHES = tuple(touch_rows()[0])
RELATIONS: dict[str, tuple[Callable[[], list[Row]], tuple[str, ...]]] = {
    MKT_002.contract: (order_rows, ORDERS),
    DAILY: (channel_rows, DAYS),
    "in.marketing.order_channels": (order_rows, ORDERS),
    "in.marketing.order_touches": (touch_rows, TOUCHES),
}
CASES = {
    "h1_2026": (dt.date(2026, 1, 1), dt.date(2026, 6, 30)),
    "feb_boundary": (dt.date(2026, 2, 1), dt.date(2026, 2, 28)),
}


class TestMkt002(RootChecks):
    """V1 to V9 and V13, V8 with the number of the orders and their value."""

    root = MKT_002

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    @pytest.mark.parametrize("contract", RELATIONS)
    def test_a_relation_equals_the_demo_estate(
        self, fresh: Fresh, binding: str, contract: str
    ) -> None:
        """Every order once, with the channel of its last touch, and the days of both marts."""
        answer, columns = RELATIONS[contract]
        rows = built_rows(fresh, MKT_002, binding, contract, columns)
        assert_same_rows(rows, answer(), columns)

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    @pytest.mark.parametrize("case", CASES)
    def test_the_daily_mart_gives_the_pivot_of_the_workbook(
        self, fresh: Fresh, binding: str, case: str
    ) -> None:
        first, last = CASES[case]
        found: dict[str, list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for row in built_rows(fresh, MKT_002, binding, DAILY, DAYS):
            if first <= row["conversion_date"] <= last:
                found[row["channel"]][0] += row["order_count"]
                found[row["channel"]][1] += row["revenue"]
        assert found == {
            row["Channel"]: [Decimal(row["OrderCount"]), Decimal(row["RevenueVND"])]
            for row in golden_file("MKT-002", case)
        }

    def test_no_visitor_leaves_staging(self, fresh: Fresh) -> None:
        assert_no_visitor_after_staging(fresh, MKT_002)


def test_the_answers_have_both_sides_of_the_lookback() -> None:
    """The only touch of WEB-000003 is exactly 30 days old, that of WEB-000004 a minute older."""
    channels = {row["order_id"]: row["channel"] for row in order_rows()}
    assert (channels["WEB-000003"], channels["WEB-000004"]) == ("SEARCH", "UNKNOWN")
    touches = {row["order_id"]: row for row in touch_rows()}
    for order, minutes in (("WEB-000003", 0), ("WEB-000004", 1)):
        gap = touches[order]["converted_at"] - touches[order]["last_channel_touch_at"]
        assert gap == dt.timedelta(days=30, minutes=minutes)
    assert touches["WEB-000004"]["last_channel"] == "SEARCH", "kept, however old it is"


def test_an_order_that_was_sent_twice_is_compared_once() -> None:
    """The decision of the owner: the manifest says what the macro removes."""
    _, manifest = manifest_of(MKT_002)
    assert list(manifest.data["legacy"]["oracle"]["deduplicate"]) == ["OrderID"]
    for case in MKT_002.cases:
        assert len(golden_file("MKT-002", case, "oracle")) > len(MKT_002.golden(case))
    orders = {row["OrderID"] for row in built().rows("MktDB", "Conversion")}
    assert len(MKT_002.golden("h1_2026")) == len(orders) == 420


def test_the_macro_that_removes_duplicates_is_a_rule_of_the_mart() -> None:
    _, manifest = manifest_of(MKT_002)
    item = "workbook:chuyen_doi_theo_kenh/vba/modules/Module1/operations[2]"
    (entry,) = [e for e in manifest.data["presentation"] if e["ref"] == item]
    assert (entry["disposition"], entry["target_ref"]) == ("mart", MKT_002.contract)


def test_the_touchpoints_come_from_the_api() -> None:
    project, manifest = manifest_of(MKT_002)
    (entry,) = manifest.data["legacy"]["upstream"]
    assert (entry["object"], entry["decision"], entry["target_ref"]) == (
        "MktDB.dbo.Touchpoint",
        "ingest_output",
        "ing.web_analytics_api.touchpoint",
    )
    listed = {str(project.artifacts[path].data["id"]) for path in manifest.data["ingestion"]}
    assert entry["target_ref"] in listed


def test_revenue_is_compared_without_tolerance() -> None:
    _, manifest = manifest_of(MKT_002)
    parity = manifest.data["parity"]
    assert parity["profile"] == "marketing/campaign_performance"
    assert parity["fail_on_total"] is True, "revenue has a total, unlike a ratio"
    found = parity["measures"]["RevenueVND"]
    assert found.get("abs_tolerance") == 0, "written down, so that the profile adds none"
    assert not found.get("rel_tolerance")
