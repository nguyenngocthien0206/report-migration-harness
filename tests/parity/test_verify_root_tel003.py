"""`harness verify TEL-003` is green at the root, with committed evidence (`telco-pack`).

Recharges by UTC hour and channel. The workbook moves the hours to local time (UTC+7) and adds them
up per day. Parity filters the legacy rows on the hour and the mart on the local day, so a wrong day
shows at the edges. Here the days of the workbook, and every hour before 2026, are compared with
the mart that verify built.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from decimal import Decimal

import pytest
from built_support import assert_same_rows, built_rows, relations_with_full_numbers
from root_migrations import TEL_003, golden_file
from root_support import Fresh, RootChecks, manifest_of
from telco_answers import recharge_rows
from verify_support import TRANSFORM_BINDINGS

COLUMNS = ("recharge_hour_at", "channel", "recharge_date", "recharge_count", "recharge_amount")
DAYS = {
    "h1_2026": (dt.date(2026, 1, 1), dt.date(2026, 6, 30)),
    "first_of_june": (dt.date(2026, 6, 1), dt.date(2026, 6, 1)),
}


class TestTel003(RootChecks):
    """V1 to V9 and V13, V8 with the number and the amount of the recharges."""

    root = TEL_003

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_mart_equals_the_demo_estate_before_the_parity_case_too(
        self, fresh: Fresh, binding: str
    ) -> None:
        """Recharges start in October 2025, and the case `h1_2026` in January."""
        wanted = recharge_rows()
        assert {row["recharge_date"].year for row in wanted} == {2025, 2026}
        rows = built_rows(fresh, TEL_003, binding, TEL_003.contract, COLUMNS)
        assert_same_rows(rows, wanted, COLUMNS)

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    @pytest.mark.parametrize("case", DAYS)
    def test_the_mart_gives_the_days_of_the_workbook(
        self, fresh: Fresh, binding: str, case: str
    ) -> None:
        first, last = DAYS[case]
        found: dict[tuple[str, str], list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for row in built_rows(fresh, TEL_003, binding, TEL_003.contract, COLUMNS):
            if first <= row["recharge_date"] <= last:
                sums = found[row["recharge_date"].isoformat(), row["channel"]]
                sums[0] += row["recharge_count"]
                sums[1] += row["recharge_amount"]
        assert found == {
            (row["RechargeDate"], row["Channel"]): [
                Decimal(row["RechargeCount"]),
                Decimal(row["AmountVND"]),
            ]
            for row in golden_file("TEL-003", case)
        }

    def test_no_relation_holds_a_full_phone_number(self, fresh: Fresh) -> None:
        """This report needs no subscriber table, so even landing has no number. TEL-001 and
        TEL-002 show that the search finds them."""
        assert relations_with_full_numbers(fresh, TEL_003) == set()


def test_a_case_filters_the_legacy_by_hour_and_the_mart_by_local_day() -> None:
    """With the hour on both sides, a mart with a wrong local day would pass."""
    _, manifest = manifest_of(TEL_003)
    for case in manifest.data["parity"]["cases"]:
        assert "RechargeHourUtc" in case["legacy_filter"], case
        assert "recharge_date" in case["target_filter"], case
        assert "recharge_hour_at" not in case["target_filter"], case


def test_recharges_are_compared_without_tolerance() -> None:
    _, manifest = manifest_of(TEL_003)
    parity = manifest.data["parity"]
    assert parity["profile"] == "telco/usage_and_recharge"
    for name, measure in parity["measures"].items():
        assert not measure.get("abs_tolerance"), name
        assert not measure.get("rel_tolerance"), name
