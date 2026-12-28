"""Solved when: broken references fail. One typo per kind of reference, in a copy of the project."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MIGRATION = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{MIGRATION}/migration.yaml"
INGEST = "ingestion/salesdb/sales_order.ingest.yaml"
PIPELINE = "pipelines/retail_daily.pipeline.yaml"
RECON_L2 = "reconciliations/retail/l2_monthly_net_revenue.recon.yaml"
RECON_L4 = "reconciliations/retail/finance_close.recon.yaml"
FIGURES = "reconciliations/control_figures/finance_close/2026-02.yaml"
MONITOR = "monitors/retail_kpi_drift.monitor.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"
REPORT = "reports/retail/monthly_net_revenue.report.yaml"
REFDATA = "reference_data/telco/recharge_channel_map.refdata.yaml"
PACK = "packs/retail-ecommerce/pack.yaml"
METRIC = "packs/retail-ecommerce/metrics/net_revenue.yaml"
LAND = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
INPUT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
LEGACY = "catalog/contracts/legacy/legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml"
MART = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
LEGACY_PRODUCT = "catalog/products/legacy/legacy.retail.salesdb-exports.odps.yaml"
TARGET_PRODUCT = "catalog/products/target/target.retail.revenue-reporting.odps.yaml"
MART_TRANSFORM = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
STAGING_TRANSFORM = "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml"

# (file, text before the id, existing id, typo). The message names the typo, the hint the real id.
TYPOS = [
    (MANIFEST, "system: ", "salesdb", "salsdb"),
    (MANIFEST, "  bundle: ", "legacy/bundle.yaml", "legacy/bundel.yaml"),
    (
        MANIFEST,
        "workbooks: [",
        "legacy/workbooks/doanh_thu_theo_thang.workbook.yaml",
        "legacy/workbooks/doanh_thu_thang.workbook.yaml",
    ),
    (
        MANIFEST,
        "contract: ",
        "legacy.retail.ret_001_vw_export_monthly_revenue",
        "legacy.retail.ret_001_vw_export_revenue",
    ),
    (MANIFEST, "- ", INGEST, "ingestion/salesdb/sales_ordr.ingest.yaml"),
    (MANIFEST, "- ", STAGING_TRANSFORM, "transforms/staging/sales/stg_sales.transform.yaml"),
    (MANIFEST, "- ", "rec.l4.retail.finance_close", "rec.l4.retail.finance_cloze"),
    (MANIFEST, "- ", DELIVERY, "deliveries/ret_001_monthly_exel.delivery.yaml"),
    (MANIFEST, "product: ", "target.retail.revenue-reporting", "target.retail.revenue-reportin9"),
    (MANIFEST, "contract: ", "mart.retail.monthly_net_revenue", "mart.retail.monthly_net_revenu3"),
    (
        MANIFEST,
        "transform: ",
        "tr.mart.retail.monthly_net_revenue",
        "tr.mart.retail.monthly_net_revenu3",
    ),
    (MANIFEST, "platforms: [", "duckdb", "dukcdb"),
    (MANIFEST, "profile: ", "retail-ecommerce/retail_sales", "retail-ecommerce/retail_salez"),
    (MANIFEST, "- ", REPORT, "reports/retail/monthly_net_revenu3.report.yaml"),
    (MANIFEST, "delivery: ", "dlv.retail.ret_001_monthly_excel", "dlv.retail.ret_001_monthly_exel"),
    (MANIFEST, "signoff: ", "signoffs/G1.yaml", "signoffs/G7.yaml"),
    (INGEST, "connection: ", "salesdb", "salsdb"),
    (INGEST, "contract: ", "sys.sales.sales_order", "sys.sales.sales_ordr"),
    (INGEST, "contract: ", "land.sales.sales_order", "land.sales.sales_ordr"),
    (PIPELINE, "ref: ", "ing.salesdb.sales_order", "ing.salesdb.sales_ordr"),
    (
        PIPELINE,
        "ref: ",
        "tr.staging.sales.stg_salesdb__sales_order",
        "tr.staging.sales.stg_salesdb__sales_ordr",
    ),
    (PIPELINE, "ref: ", "rec.l2.retail.monthly_net_revenue", "rec.l2.retail.monthly_net_revenu3"),
    (PIPELINE, "ref: ", "rpt.retail.monthly_net_revenue", "rpt.retail.monthly_net_revenu3"),
    (PIPELINE, "ref: ", "dlv.retail.ret_001_monthly_excel", "dlv.retail.ret_001_monthly_exel"),
    (PIPELINE, "- [ing_orders, ", "recon_l0_orders", "recon_l0_ordrs"),
    (RECON_L2, "left:  {ref: ", "in.sales.orders", "in.sales.ordrs"),
    (RECON_L2, "pipeline: ", "pl.retail_daily", "pl.retail_dialy"),
    (RECON_L2, "after: ", "mart_revenue", "mart_revenu3"),
    (
        RECON_L4,
        "right: {ref: ",
        FIGURES,
        "reconciliations/control_figures/finance_close/2026-03.yaml",
    ),
    (
        FIGURES,
        "sign_off: ",
        f"{MIGRATION}/signoffs/G2.yaml",
        f"{MIGRATION}/signoffs/G7.yaml",
    ),
    (MONITOR, "target: ", "mart.retail.monthly_net_revenue", "mart.retail.monthly_net_revenu3"),
    (MONITOR, "metric: ", "retail-ecommerce/net_revenue@1", "retail-ecommerce/net_revenu3@1"),
    (MONITOR, "pipeline: ", "pl.retail_daily", "pl.retail_dialy"),
    (MONITOR, "after: ", "mart_revenue", "mart_revenu3"),
    (DELIVERY, "report: ", "rpt.retail.monthly_net_revenue", "rpt.retail.monthly_net_revenu3"),
    (DELIVERY, "retention: ", "delivery_short", "delivery_shrt"),
    (DELIVERY, 'replaces_distribution: "', "RET-001#dist-1", "RET-001#dist-9"),
    (
        REPORT,
        "name: revenue\n    from: ",
        "target.retail.revenue-reporting/monthly_net_revenue",
        "target.retail.revenue-reporting/monthly_net_revenu3",
    ),
    (REPORT, "metrics: [", "retail-ecommerce/net_revenue@1", "retail-ecommerce/net_revenu3@1"),
    (REPORT, "dataset: ", "revenue_by_month", "revenue_by_moth"),
    (
        REPORT,
        "deliveries: [",
        "dlv.retail.ret_001_monthly_excel",
        "dlv.retail.ret_001_monthly_exel",
    ),
    (REFDATA, "contract: ", "ref.telco.recharge_channel_map", "ref.telco.recharge_chanel_map"),
    (REFDATA, "data_file: ", "recharge_channel_map.csv", "recharge_chanel_map.csv"),
    (METRIC, "- ", "fixtures/net_revenue/basic.yaml", "fixtures/net_revenue/basik.yaml"),
    (PACK, "- {name: ", "core", "cor3"),
    (LAND, "value: ", "ing.salesdb.sales_order", "ing.salesdb.sales_ordr"),
    (LAND, "value: ", "landing_90d", "landing_09d"),
    (LAND, "property: harness.platform, value: ", "fabric", "fabrik"),
    (
        INPUT,
        "value: ",
        "tr.staging.sales.stg_salesdb__sales_order",
        "tr.staging.sales.stg_salesdb__sales_ordr",
    ),
    (INPUT, "value: ", "retail-ecommerce/orders@1", "retail-ecomerce/orders@1"),
    (INPUT, "name: is_deleted, logicalType: boolean, required: true, classification: ",
     "internal", "intrenal"),
    (LEGACY, "value: ", "legacy_archive", "legacy_archiv"),
    (MART, "value: ", "acc.retail.revenue_readers", "acc.retail.revenu_readers"),
    (MART, "value: ", "retail-ecommerce/net_revenue@1", "retail-ecommerce/net_revenu3@1"),
    (
        MART,
        "value: ",
        "legacy.retail.ret_001_vw_export_monthly_revenue@1.0.0",
        "legacy.retail.ret_001_vw_export_monthly_revenu3@1.0.0",
    ),
    (LEGACY_PRODUCT, "value: ", "target.retail.revenue-reporting",
     "target.retail.revenu-reporting"),
    (TARGET_PRODUCT, "value: ", "legacy.retail.salesdb-exports", "legacy.retail.salesdb-export5"),
    (f"{MIGRATION}/signoffs/G3.yaml", "migration: ", "RET-001", "RET-009"),
    (
        f"{MIGRATION}/signoffs/G3.yaml",
        "path: ",
        f"{MIGRATION}/evidence/summary.json",
        f"{MIGRATION}/evidence/sumary.json",
    ),
    (
        MANIFEST,
        "pvtRevenue/layout\", disposition: report, target_ref: \"rpt.retail.monthly_net_revenue#",
        "overview",
        "overvew",
    ),
    (MANIFEST, "keys: {ReportMonth: ", "report_month", "report_mnth"),
    (MANIFEST, "      column: ", "net_revenue", "net_revenu3"),
    ("waves/wave-1.yaml", "migrations: [", "RET-001", "RET-009"),
    ("standards/waivers.yaml", "rule: ", "NAM-003", "NAM-009"),
    ("standards/waivers.yaml", 'target: "', "land.sales.sales_order", "land.sales.sales_ordr"),
    (
        "governance/policies/access.yaml",
        "ports: [",
        "target.retail.revenue-reporting/monthly_net_revenue",
        "target.retail.revenue-reporting/monthly_net_revenu3",
    ),
    ("governance/policies/ai_usage.yaml", "retention_class: ", "audit_long", "audit_lnog"),
    ("governance/policies/ai_usage.yaml", "environments_allowed_for_agents: [", "dev", "dve"),
    ("platforms/databricks/profile.yaml", "sqlserver:\n      native: ",
     "lakeflow_connect", "lakeflow_conect"),
    ("harness.yaml", "- {name: ", "telco", "telko"),
    ("harness.yaml", "reference_engine: ", "duckdb", "dukcdb"),
    ("harness.yaml", "transform: {default: [", "plain_sql", "plane_sql"),
    ("harness.yaml", "report: {default: [", "excel", "exel"),
    ("harness.yaml", "dev:  {platform: duckdb, connections: [", "salesdb", "salsdb"),
]  # fmt: skip


@pytest.mark.parametrize(("file", "before", "real", "typo"), TYPOS)
def test_broken_reference_is_reported(
    edit: Edit, expect_finding: Expect, file: str, before: str, real: str, typo: str
) -> None:
    line = edit(file, before + real, before + typo)
    expect_finding(file, "V2/reference", typo, real, line=line)


@pytest.mark.parametrize(
    ("file", "old", "new", "rule", "text"),
    [
        (MART_TRANSFORM, "contract: mart.retail.monthly_net_revenue",
         "contract: mart.retail.monthly_net_revenu3", "TRF-001", "mart.retail.monthly_net_revenu3"),
        (MART_TRANSFORM, "orders: in.sales.orders", "orders: in.sales.ordrs",
         "TRF-001", "in.sales.ordrs"),
        (STAGING_TRANSFORM, "sql: stg_salesdb__sales_order.sql", "sql: stg_salesdb__order.sql",
         "TRF-001", "stg_salesdb__order.sql"),
        (INGEST, "lakeflow_connect: {", "lakeflow_conect: {", "ING-004", "lakeflow_connect"),
        (TARGET_PRODUCT, "contractId: in.sales.orders", "contractId: in.sales.ordrs",
         "PRD-002", "in.sales.ordrs"),
        # The contract exists but has the wrong kind for the port.
        (TARGET_PRODUCT, "contractId: mart.retail.monthly_net_revenue",
         "contractId: in.sales.orders", "PRD-002", "in.sales.orders"),
        (TARGET_PRODUCT, "contractId: in.sales.orders", "contractId: sys.sales.sales_order",
         "PRD-002", "sys.sales.sales_order"),
        (LEGACY_PRODUCT, "contractId: legacy.retail.ret_001_vw_export_monthly_revenue",
         "contractId: mart.retail.monthly_net_revenue", "PRD-002",
         "mart.retail.monthly_net_revenue"),
        # The contract exists, but it is no input port of the product.
        (MANIFEST, "inputs: [in.sales.orders]", "inputs: [land.sales.sales_order]",
         "PRD-003", "land.sales.sales_order"),
    ],
)  # fmt: skip
def test_broken_reference_with_its_own_rule(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, rule: str, text: str
) -> None:
    expect_finding(file, rule, text, line=edit(file, old, new))


@pytest.mark.parametrize(
    ("file", "old", "new", "text"),
    [
        (  # An ODCS server type without a platform profile (D-045).
            LAND,
            "type: databricks\n    catalog: dev\n",
            "type: postgres\n    host: localhost\n    port: 5432\n    database: dev\n",
            "postgres",
        ),
        (
            "governance/legal_holds.yaml",
            "holds: []",
            "holds: [{id: hold-1, contract: mart.retail.nothing, reason: Test., "
            'from: "2026-01-01"}]',
            "mart.retail.nothing",
        ),
        (
            "catalog/conformed_dimensions.yaml",
            "dimensions: []",
            "dimensions: [{dimension: region, product: target.retail.revenue-reporting, "
            "contract: mart.retail.nothing}]",
            "mart.retail.nothing",
        ),
        ("standards/rules/naming.yaml", "id: NAM-003", "id: NAM-001", "NAM-001"),  # used twice
    ],
)
def test_reference_without_a_close_match_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, text: str
) -> None:
    edit(file, old, new)
    expect_finding(file, "V2/reference", text)


def test_unknown_automatic_recon_is_reported(edit: Edit, expect_finding: Expect) -> None:
    """Automatic recons have no file, but they still belong to an existing ingestion spec."""
    line = edit(PIPELINE, "rec.l0.salesdb.sales_order", "rec.l0.salesdb.sales_ordr")
    expect_finding(PIPELINE, "V2/reference", "rec.l0.salesdb.sales_ordr", line=line)


def test_deleted_contract_breaks_every_file_that_names_it(
    project: Path, expect_finding: Expect
) -> None:
    (project / INPUT).unlink()
    expect_finding(STAGING_TRANSFORM, "TRF-001", "in.sales.orders", line=7)
    expect_finding(MART_TRANSFORM, "TRF-001", "in.sales.orders", line=11)
    expect_finding(TARGET_PRODUCT, "PRD-002", "in.sales.orders", line=20)
    expect_finding(RECON_L2, "V2/reference", "in.sales.orders", line=7)


def _second_table(project: Path, stem: str, old: str, new: str) -> str:
    """Copy the reference table under another name, with one more change of its spec."""
    text = (project / REFDATA).read_text(encoding="utf-8")
    text = text.replace("id: ref.telco.recharge_channel_map", f"id: ref.telco.{stem}")
    assert old in text
    path = REFDATA.replace("recharge_channel_map", stem)
    (project / path).write_text(text.replace(old, new), encoding="utf-8")
    return path


def test_a_second_reference_table_for_a_contract_is_reported(
    project: Path, expect_finding: Expect
) -> None:
    path = _second_table(project, "a_copy", "update_cadence: on_change", "update_cadence: monthly")
    expect_finding(path, "V2/reference", REFDATA, "one table")


def test_two_reference_tables_with_one_name_are_reported(
    project: Path, expect_finding: Expect
) -> None:
    """Both would load as `recharge_channel_map`, and one binding overwrites silently."""
    contract = "catalog/contracts/reference/ref.telco.recharge_channel_map.odcs.yaml"
    text = (project / contract).read_text(encoding="utf-8")
    text = text.replace("id: ref.telco.recharge_channel_map", "id: ref.telco.a_copy")
    copy = contract.replace("recharge_channel_map", "a_copy")
    (project / copy).write_text(text, encoding="utf-8")
    path = _second_table(
        project, "a_copy", "contract: ref.telco.recharge_channel_map", "contract: ref.telco.a_copy"
    )
    expect_finding(path, "V2/reference", "also called `recharge_channel_map`")


def test_a_reference_table_in_the_folder_of_another_domain_is_reported(
    project: Path, expect_finding: Expect
) -> None:
    folder = project / "reference_data"
    (folder / "telco").rename(folder / "retail")
    expect_finding(REFDATA.replace("/telco/", "/retail/"), "V2/reference", "reference_data/telco/")


def test_a_transform_that_writes_a_reference_table_is_reported(
    edit: Edit, expect_finding: Expect
) -> None:
    line = edit(
        MART_TRANSFORM,
        "contract: mart.retail.monthly_net_revenue",
        "contract: ref.telco.recharge_channel_map",
    )
    expect_finding(MART_TRANSFORM, "TRF-001", "is reference data", line=line)


def test_id_used_twice_is_reported(project: Path) -> None:
    from harness.core.lint import lint

    copy = "reconciliations/retail/finance_close_copy.recon.yaml"
    shutil.copy(project / RECON_L4, project / copy)
    found = [f for f in lint(project).findings if f.rule == "V2/reference"]
    assert found
    assert all("rec.l4.retail.finance_close" in f.message for f in found)
    # Both files are named, so that the reader knows which two to compare.
    text = " ".join(f"{f.location} {f.message} {f.hint}" for f in found)
    assert copy in text
    assert RECON_L4 in text


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        ("governance/approval_matrix.yaml", "G3: {any_of: [migration_lead]}",
         "G3: {any_of: [migration_leed]}"),
        ("infrastructure/dev/retail.resources.yaml", "roles: [platform_owner]",
         "roles: [platform_ownr]"),
    ],
)  # fmt: skip
def test_unknown_role_is_reported(project: Path, edit: Edit, file: str, old: str, new: str) -> None:
    """Roles are a fixed list (SPEC 26.1), so a schema finding is as good as a reference one."""
    from harness.core.lint import lint

    line = edit(file, old, new)
    found = [f for f in lint(project).findings if f.location == f"{file}:{line}"]
    assert found
    assert {f.rule for f in found} <= {"V2/reference", "V2/schema"}
