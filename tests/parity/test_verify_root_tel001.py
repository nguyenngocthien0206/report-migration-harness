"""`harness verify TEL-001` is green at the root, with committed evidence (`telco-pack`).

ARPU by month and phone prefix. Parity compares the revenue and the average daily actives with the
emulated view. The rest of the mart, and what people read in the workbook, is compared here with the
demo estate, straight from the mart that verify built.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction

import pytest
from built_support import assert_no_full_number_after_landing, assert_same_rows, built_rows, plain
from root_migrations import TEL_001, TEST_SIMS, golden_file
from root_support import Fresh, RootChecks, manifest_of
from telco_answers import arpu_rows, nearest
from verify_support import TRANSFORM_BINDINGS

COLUMNS = (
    "report_month",
    "msisdn_prefix",
    "revenue",
    "revenue_thousand_vnd",
    "active_subscriber_days",
    "average_daily_active_subscribers",
    "arpu",
)


class TestTel001(RootChecks):
    """V1 to V9 and V13, V8 with revenue, active days, average daily actives and ARPU."""

    root = TEL_001

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_every_column_of_the_mart_equals_the_demo_estate(
        self, fresh: Fresh, binding: str
    ) -> None:
        """ARPU has no legacy column at this grain, so parity says nothing about it."""
        rows = built_rows(fresh, TEL_001, binding, TEL_001.contract, COLUMNS)
        assert_same_rows(rows, arpu_rows(), COLUMNS)

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_mart_gives_the_months_of_the_workbook(self, fresh: Fresh, binding: str) -> None:
        """The pivot adds the prefixes up and divides the sums, never the ARPU of the prefixes."""
        sums: dict[str, list[Fraction]] = defaultdict(lambda: [Fraction(0), Fraction(0)])
        for row in built_rows(fresh, TEL_001, binding, TEL_001.contract, COLUMNS):
            sums[row["report_month"]][0] += Fraction(row["revenue_thousand_vnd"])
            sums[row["report_month"]][1] += Fraction(row["average_daily_active_subscribers"])
        found = {
            month: (nearest(revenue, 2), nearest(actives, 4), nearest(revenue / actives, 4))
            for month, (revenue, actives) in sums.items()
        }
        assert found == {
            row["ReportMonth"]: tuple(
                Decimal(row[name]) for name in ("RevenueKVND", "AvgDailyActives", "ARPU")
            )
            for row in golden_file("TEL-001", "h1_2026")
        }

    def test_no_full_phone_number_leaves_landing(self, fresh: Fresh) -> None:
        assert_no_full_number_after_landing(fresh, TEL_001)


def test_the_golden_answer_leaves_out_the_test_sims_and_only_them() -> None:
    for case, name in TEL_001.cases.items():
        rows = golden_file("TEL-001", name, "oracle")
        kept = TEL_001.golden(case)
        assert {row["MsisdnPrefix"] for row in rows} > set(TEST_SIMS)
        assert len(kept) == len([r for r in rows if r["MsisdnPrefix"] not in TEST_SIMS]) > 0
    # What people read for February, in thousand VND, is the sum of the prefixes that are left.
    (february,) = golden_file("TEL-001", "feb_boundary")
    assert TEL_001.total("feb_boundary", "RevenueVND") == Decimal(february["RevenueKVND"])


def test_the_test_sims_are_left_out_of_the_oracle_and_revenue_has_no_tolerance() -> None:
    _, manifest = manifest_of(TEL_001)
    postfilter = str(manifest.data["legacy"]["oracle"]["postfilter"])
    assert all(prefix in postfilter for prefix in TEST_SIMS), postfilter
    revenue = manifest.data["parity"]["measures"]["RevenueVND"]
    assert str(revenue["legacy_expr"]).replace(" ", "") in ("RevenueVND/1000", "RevenueVND*0.001")
    assert revenue["column"] == "revenue_thousand_vnd"
    assert revenue["abs_tolerance"] == 0, "written down, so that no profile adds one"
    assert not revenue.get("rel_tolerance")


def test_a_number_is_compared_without_its_scale() -> None:
    """The helper itself: 1.50 and 1.5 are the same number, 1.5 and 1.4999 are not."""
    assert plain(Decimal("1.50")) == plain(Decimal("1.5")) == plain(1.5) != plain(1.4999)
