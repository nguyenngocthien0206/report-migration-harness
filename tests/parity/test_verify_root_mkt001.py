"""`harness verify MKT-001` is green at the root, with committed evidence (`marketing-pack`).

Spend, attributed revenue and ROAS by month and campaign. Parity has February and June, so here all
six months are compared with the demo estate, and the touches and the rates that the mart reads.
"""

from __future__ import annotations

import re
from decimal import Decimal

import pytest
from built_support import assert_no_visitor_after_staging, assert_same_rows, built_rows
from estate_support import built
from marketing_answers import CAMPAIGN, MONTHS, campaign_rows, rate_rows, spend_rows, touch_rows
from root_migrations import MKT_001, ROOT
from root_support import Fresh, RootChecks, manifest_of
from verify_support import TRANSFORM_BINDINGS

from estate.expected_marketing import rates

UPSTREAM = {
    "MktDB.dbo.AdSpendDaily": "ing.adspend_drop.ad_spend",
    "MktDB.dbo.Touchpoint": "ing.web_analytics_api.touchpoint",
}
INPUTS = {
    "in.marketing.campaign_spend": spend_rows,
    "in.marketing.order_touches": touch_rows,
    "in.marketing.fx_rates": rate_rows,
}


class TestMkt001(RootChecks):
    """V1 to V9 and V13, V8 with the spend in VND, the attributed revenue and ROAS."""

    root = MKT_001

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    def test_the_mart_equals_the_workbook_for_every_month(self, fresh: Fresh, binding: str) -> None:
        """February and June are the control: V9 compares them as well."""
        wanted = campaign_rows()
        assert {row["report_month"] for row in wanted} == set(MONTHS)
        rows = built_rows(fresh, MKT_001, binding, MKT_001.contract, CAMPAIGN)
        assert_same_rows(rows, wanted, CAMPAIGN)

    @pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
    @pytest.mark.parametrize("contract", INPUTS)
    def test_what_the_mart_reads_equals_the_demo_estate(
        self, fresh: Fresh, binding: str, contract: str
    ) -> None:
        """Last touches of any age, the spend of drafts too, and one rate per month."""
        wanted = INPUTS[contract]()
        columns = tuple(wanted[0])
        rows = built_rows(fresh, MKT_001, binding, contract, columns)
        assert_same_rows(rows, wanted, columns)

    def test_no_visitor_leaves_staging(self, fresh: Fresh) -> None:
        assert_no_visitor_after_staging(fresh, MKT_001)


def test_the_answers_have_the_cases_that_a_wrong_mart_would_miss() -> None:
    """A paused campaign with spend, no spend at all, and spend that brought no order."""
    rows = campaign_rows()
    assert any(row["status"] == "PAUSED" and row["spend_usd"] > 0 for row in rows)
    assert any(row["roas"] is None and row["attributed_revenue"] > 0 for row in rows)
    assert any(row["roas"] == 0 and row["spend"] > 0 for row in rows)
    assert "DRAFT" not in {row["status"] for row in rows}
    assert any(row["campaign_status"] == "DRAFT" and row["spend_usd"] > 0 for row in spend_rows())


@pytest.mark.parametrize("table", UPSTREAM)
def test_a_table_that_files_or_an_api_fill_is_read_from_there(table: str) -> None:
    project, manifest = manifest_of(MKT_001)
    (entry,) = [e for e in manifest.data["legacy"]["upstream"] if e["object"] == table]
    assert (entry["decision"], entry.get("target_ref")) == ("ingest_output", UPSTREAM[table])
    listed = {str(project.artifacts[path].data["id"]) for path in manifest.data["ingestion"]}
    assert UPSTREAM[table] in listed


def test_the_rates_of_the_legacy_side_are_those_of_the_sheet() -> None:
    """Written in the manifest, so that a wrong rate in the reference table is a difference."""
    _, manifest = manifest_of(MKT_001)
    measures = manifest.data["parity"]["measures"]
    wanted = {month: Decimal(rate) for month, rate in rates(built()).items()}
    assert set(wanted) == set(MONTHS)
    for name in ("SpendVND", "ROAS"):
        text = " ".join(str(measures[name]["legacy_expr"]).split())
        found = re.findall(r"when '(\d{4}-\d{2})' then (\d+(?:\.\d+)?)", text)
        assert {month: Decimal(rate) for month, rate in found} == wanted, name
        assert "else" not in text, "a month without a rate is empty, not another rate"


def test_only_roas_has_a_tolerance_and_money_has_none() -> None:
    _, manifest = manifest_of(MKT_001)
    parity = manifest.data["parity"]
    assert parity["profile"] == "marketing/campaign_performance"
    for name in ("SpendUSD", "RevenueVND", "SpendVND"):
        found = parity["measures"][name]
        assert found.get("abs_tolerance") == 0, "written down, so that the profile adds none"
        assert not found.get("rel_tolerance")
    assert Decimal(str(parity["measures"]["ROAS"].get("abs_tolerance", 0))) <= Decimal("0.0001")


def test_the_oracle_is_the_emulated_procedure() -> None:
    _, manifest = manifest_of(MKT_001)
    legacy = manifest.data["legacy"]
    assert legacy["object"] == "MktDB.dbo.usp_ExportCampaignSpendRevenue"
    assert "deduplicate" not in legacy["oracle"], "the procedure counts an order once itself"
    assert (ROOT / MKT_001.folder / "legacy" / "bundle.yaml").is_file()
