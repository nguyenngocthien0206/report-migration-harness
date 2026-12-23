"""Solved when: an unknown `harness.*` property, manifest field or config key fails with a hint."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.artifacts import MODELS
from harness.core.layout import kind_of
from harness.core.lint import lint

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MIGRATION = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{MIGRATION}/migration.yaml"
EVIDENCE = f"{MIGRATION}/evidence/summary.json"
LAND = "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
INPUT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
SYSTEM = "catalog/contracts/system/sys.sales.sales_order.odcs.yaml"
MART = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
PRODUCT = "catalog/products/target/target.retail.revenue-reporting.odps.yaml"

# One file of every kind. Kinds without a model of their own use the vendored schemas.
FILES = {
    "access_policy": "governance/policies/access.yaml",
    "ai_usage_policy": "governance/policies/ai_usage.yaml",
    "approval_matrix": "governance/approval_matrix.yaml",
    "bundle": f"{MIGRATION}/legacy/bundle.yaml",
    "change_policy": "governance/policies/change.yaml",
    "classification_policy": "governance/policies/classification.yaml",
    "config": "harness.yaml",
    "conformed_dimensions": "catalog/conformed_dimensions.yaml",
    "contract": MART,
    "control_figure": "reconciliations/control_figures/finance_close/2026-02.yaml",
    "delivery": "deliveries/ret_001_monthly_excel.delivery.yaml",
    "evidence": EVIDENCE,
    "functions": "platforms/_canonical/functions.yaml",
    "glossary": "packs/retail-ecommerce/glossary/terms.yaml",
    "ingest": "ingestion/salesdb/sales_order.ingest.yaml",
    "inventory": "inventory/inventory.yaml",
    "legal_holds": "governance/legal_holds.yaml",
    "manifest": MANIFEST,
    "metric": "packs/retail-ecommerce/metrics/net_revenue.yaml",
    "metric_fixture": "packs/retail-ecommerce/metrics/fixtures/net_revenue/basic.yaml",
    "monitor": "monitors/retail_kpi_drift.monitor.yaml",
    "pack": "packs/retail-ecommerce/pack.yaml",
    "pack_check": "packs/retail-ecommerce/checks/order_lines_sum_equals_order_total.yaml",
    "parity_profile": "packs/retail-ecommerce/parity-profiles/retail_sales.yaml",
    "pipeline": "pipelines/retail_daily.pipeline.yaml",
    "plan": "inventory/plan.yaml",
    "platform_profile": "platforms/databricks/profile.yaml",
    "principals": "governance/principals.yaml",
    "product": PRODUCT,
    "purposes_policy": "governance/policies/purposes.yaml",
    "recon": "reconciliations/retail/finance_close.recon.yaml",
    "refdata": "reference_data/telco/recharge_channel_map.refdata.yaml",
    "refdata_approval": "reference_data/telco/recharge_channel_map.approval.yaml",
    "report": "reports/retail/monthly_net_revenue.report.yaml",
    "residency_policy": "governance/policies/residency.yaml",
    "resources": "infrastructure/dev/retail.resources.yaml",
    "retention_policy": "governance/policies/retention.yaml",
    "roles": "governance/roles.yaml",
    "rules": "standards/rules/naming.yaml",
    "signoff": f"{MIGRATION}/signoffs/G4.yaml",
    "transform": "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml",
    "typemap": "platforms/databricks/typemap.yaml",
    "standards": "standards/standards.yaml",
    "waivers": "standards/waivers.yaml",
    "wave": "waves/wave-1.yaml",
    "workbook_bundle": f"{MIGRATION}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml",
}

RULES = {
    "contract": "CON-001",
    "ingest": "ING-001",
    "pack": "PCK-001",
    "product": "PRD-001",
    "signoff": "SGN-001",
    "transform": "TRF-001",
}


def test_the_table_has_every_kind() -> None:
    assert set(FILES) == set(MODELS) - {"function_overrides"} | {"contract", "product"}


@pytest.mark.parametrize(("kind", "file"), FILES.items())
def test_unknown_top_level_key_is_reported(
    project: Path, edit: Edit, expect_finding: Expect, kind: str, file: str
) -> None:
    assert kind_of(file) == kind
    line: int | None
    if file == EVIDENCE:
        edit(file, '{\n  "harness_version"', '{\n  "zzz_unknown": 1,\n  "harness_version"')
        line = None  # JSON locations may have no line
    else:
        text = (project / file).read_text(encoding="utf-8")
        (project / file).write_text(f"{text}zzz_unknown: 1\n", encoding="utf-8")
        line = text.count("\n") + 1
    expect_finding(file, RULES.get(kind, "V2/schema"), "zzz_unknown", line=line)


@pytest.mark.parametrize(
    ("kind", "old", "new", "known"),
    [
        ("manifest", "priority: high", "priorty: high", "priority"),
        ("manifest", "\nparity:", "\nparitty:", "parity"),
        ("config", "environments:\n", "enviroments:\n", "environments"),
        ("config", "sandbox: {", "sandbx: {", "sandbox"),
        ("ingest", "schema_evolution: {", "schema_evolutoin: {", "schema_evolution"),
        ("transform", "materialization: table", "materialisation: table", "materialization"),
        ("pipeline", "retries: {", "retrys: {", "retries"),
        ("contract", "slaProperties:", "slaPropertys:", "slaProperties"),
        ("product", "outputPorts:", "outputPort:", "outputPorts"),
        ("signoff", "requested_at:", "requestd_at:", "requested_at"),
        ("pack", "depends_on:", "depend_on:", "depends_on"),
    ],
)
def test_misspelt_key_gets_the_known_key_as_hint(
    edit: Edit, expect_finding: Expect, kind: str, old: str, new: str, known: str
) -> None:
    file = FILES[kind]
    line = edit(file, old, new)
    typo = new.strip().partition(":")[0]
    rule = RULES.get(kind, "V2/schema")
    expect_finding(file, rule, f"`{typo}`", f"Did you mean `{known}`?", line=line)


@pytest.mark.parametrize(
    ("file", "old", "new", "rule", "key", "hint"),
    [
        (MANIFEST, "    postfilter: null", "    postfiltre: null", "V2/schema",
         "postfiltre", "Did you mean `postfilter`?"),
        (MANIFEST, "gating: false}", "gating: false, locked: true}", "V2/schema",
         "locked", "gating"),
        (MANIFEST, "    - name: feb_boundary\n", "    - name: feb_boundary\n      skip: true\n",
         "V2/schema", "skip", "target_filter"),
        (MANIFEST, "{column: order_count, abs_tolerance: 0}",
         "{column: order_count, abs_tolerence: 0}", "V2/schema",
         "abs_tolerence", "Did you mean `abs_tolerance`?"),
        ("harness.yaml", "timeout_seconds: 60", "timeout_second: 60", "V2/schema",
         "timeout_second", "Did you mean `timeout_seconds`?"),
        ("harness.yaml", "  bssdb:   {type: database,", "  bssdb:   {type: database, pasword: x,",
         "V2/schema", "pasword", "read_only"),
        ("harness.yaml", "  transform: {default:", "  transfrom: {default:", "V2/schema",
         "transfrom", "Did you mean `transform`?"),
        ("harness.yaml", "deploy: false, promotion_gate: G3}",
         "deploys: false, promotion_gate: G3}", "V2/schema",
         "deploys", "Did you mean `deploy`?"),
    ],
)  # fmt: skip
def test_unknown_nested_key_is_reported(
    edit: Edit,
    expect_finding: Expect,
    file: str,
    old: str,
    new: str,
    rule: str,
    key: str,
    hint: str,
) -> None:
    line = edit(file, old, new)
    expect_finding(file, rule, key, hint, line=line)


PORT_END = "    contractId: mart.retail.monthly_net_revenue\n"


def port_property(name: str, value: str) -> str:
    entry = f"      - {{property: {name}, value: {value}}}\n"
    return f"{PORT_END}    customProperties:\n{entry}"


@pytest.mark.parametrize(
    ("file", "old", "new", "known"),
    [
        (INPUT, "property: harness.retentionClass", "property: harness.retentionClas",
         "harness.retentionClass"),
        (MART, "          - property: harness.controlTotal",
         "          - property: harness.controlTotals", "harness.controlTotal"),
        (LAND, "{property: harness.platform,", "{property: harness.platfrom,",
         "harness.platform"),
        (PRODUCT, "property: harness.replaces", "property: harness.replace",
         "harness.replaces"),
        (PRODUCT, PORT_END, port_property("harness.accessMode", "[sql]"), "harness.accessModes"),
    ],
)  # fmt: skip
def test_unknown_harness_property_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, known: str
) -> None:
    edit(file, old, new)
    rule = "PRD-001" if file == PRODUCT else "CON-001"
    # The line of the property, or of the entry that holds it.
    expect_finding(file, rule, f"Did you mean `{known}`?")


@pytest.mark.parametrize("zone", ["Asia/Saigonn", "UTC+7", ""])
def test_business_timezone_is_an_iana_name(edit: Edit, expect_finding: Expect, zone: str) -> None:
    edit(MART, "value: Asia/Ho_Chi_Minh                  # report months", f'value: "{zone}"  # x')
    expect_finding(MART, "CON-001", "harness.businessTimezone")


@pytest.mark.parametrize(
    ("file", "old", "new", "name"),
    [
        (MART, "property: harness.regulatory\n    value: false",
         "property: harness.metricRef\n    value: retail-ecommerce/net_revenue@1",
         "harness.metricRef"),  # belongs to a column
        (MART, "property: harness.controlTotal\n            value: true",
         "property: harness.regulatory\n            value: true",
         "harness.regulatory"),  # belongs to the contract
        (INPUT, "property: harness.transform\n    value: tr.staging.sales.stg_salesdb__sales_order",
         "property: harness.migratedFrom\n    value: "
         "legacy.retail.ret_001_vw_export_monthly_revenue@1.0.0",
         "harness.migratedFrom"),  # mart contracts only
        (INPUT, "property: harness.transform\n    value: tr.staging.sales.stg_salesdb__sales_order",
         "property: harness.businessTimezone\n    value: Asia/Ho_Chi_Minh",
         "harness.businessTimezone"),  # mart contracts only (D-047)
        (SYSTEM, "property: harness.retentionClass\n    value: source_system",
         "property: harness.ingestionSpec\n    value: ing.salesdb.sales_order",
         "harness.ingestionSpec"),  # land contracts only
        (SYSTEM, "        description: Soft delete flag.\n",
         "        description: Soft delete flag.\n        customProperties:\n"
         "          - {property: harness.controlTotal, value: true}\n",
         "harness.controlTotal"),  # not in sys contracts
        (LAND, "type: databricks\n    catalog: dev\n    schema: landing_salesdb\n",
         "type: databricks\n    catalog: dev\n    schema: landing_salesdb\n"
         "    customProperties:\n      - {property: harness.platform, value: databricks}\n",
         "harness.platform"),  # only with `type: custom` (D-045)
        (INPUT, "property: harness.transform\n    value: tr.staging.sales.stg_salesdb__sales_order",
         "property: harness.physical\n    value: {cluster_by: [order_id]}",
         "harness.physical"),  # land contracts only (D-051)
        (PRODUCT, "property: harness.replaces\n    value: legacy.retail.salesdb-exports",
         "property: harness.accessModes\n    value: [sql]",
         "harness.accessModes"),  # belongs to an output port
        (PRODUCT, PORT_END, port_property("harness.replaces", "legacy.retail.salesdb-exports"),
         "harness.replaces"),  # belongs to the product
    ],
)  # fmt: skip
def test_harness_property_in_a_wrong_place_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, name: str
) -> None:
    edit(file, old, new)
    expect_finding(file, "PRD-001" if file == PRODUCT else "CON-001", name)


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        (PRODUCT, PORT_END, port_property("harness.accessModes", "[sql, delivery]")),
        (INPUT, "description: Order total in VND including 10 percent VAT.\n",
         "description: Order total in VND including 10 percent VAT.\n        customProperties:\n"
         "          - {property: harness.controlTotal, value: true}\n"),
        (MART, "property: harness.regulatory\n    value: false",
         "property: harness.costBudget\n    value: {max_seconds: 5, max_bytes_scanned: 1000}"),
        # Only the `harness.` prefix is ours; teams may add their own properties.
        (MART, "property: harness.regulatory\n    value: false",
         "property: team.costCenter\n    value: finance"),
    ],
)  # fmt: skip
def test_known_property_in_its_place_passes(
    project: Path, edit: Edit, file: str, old: str, new: str
) -> None:
    edit(file, old, new)
    # The mart contract is already approved, so any change also changes its oracle.
    assert [f for f in lint(project).findings if f.rule != "V2/oracle"] == []
