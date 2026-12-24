"""The example project is made of `docs/examples/`, and its recorded hashes are real."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.refdata.versions import digest_of

MIGRATION = "migrations/RET-001-monthly-net-revenue"
FIXTURES = "packs/retail-ecommerce/metrics/fixtures"

# File in docs/examples -> file in tests/fixtures/examples.
COPIES = {
    "analysis.md": f"{MIGRATION}/analysis.md",
    "binding-template.metricflow.orders.yml": (
        "packs/retail-ecommerce/binding_templates/metricflow/orders.yml"
    ),
    "bundle.yaml": f"{MIGRATION}/legacy/bundle.yaml",
    "canonical-functions.excerpt.yaml": "platforms/_canonical/functions.yaml",
    "contracts/in.sales.orders.odcs.yaml": "catalog/contracts/input/in.sales.orders.odcs.yaml",
    "contracts/land.sales.sales_order.odcs.yaml": (
        "catalog/contracts/landing/land.sales.sales_order.odcs.yaml"
    ),
    "contracts/legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml": (
        "catalog/contracts/legacy/legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml"
    ),
    "contracts/mart.retail.monthly_net_revenue.odcs.yaml": (
        "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
    ),
    "contracts/ref.telco.recharge_channel_map.odcs.yaml": (
        "catalog/contracts/reference/ref.telco.recharge_channel_map.odcs.yaml"
    ),
    "contracts/sys.sales.sales_order.odcs.yaml": (
        "catalog/contracts/system/sys.sales.sales_order.odcs.yaml"
    ),
    "control-figure.yaml": "reconciliations/control_figures/finance_close/2026-02.yaml",
    "delivery.yaml": "deliveries/ret_001_monthly_excel.delivery.yaml",
    "evidence-summary.json": f"{MIGRATION}/evidence/summary.json",
    "glossary.yaml": "packs/retail-ecommerce/glossary/terms.yaml",
    "harness.yaml": "harness.yaml",
    "ingest.yaml": "ingestion/salesdb/sales_order.ingest.yaml",
    "inventory.yaml": "inventory/inventory.yaml",
    "legacy/vw_ExportMonthlyRevenue.sql": f"{MIGRATION}/legacy/vw_ExportMonthlyRevenue.sql",
    "metric-fixture.net_revenue.pending_and_cancelled.yaml": (
        f"{FIXTURES}/net_revenue/pending_and_cancelled.yaml"
    ),
    "metric.net_revenue.yaml": "packs/retail-ecommerce/metrics/net_revenue.yaml",
    "migration.yaml": f"{MIGRATION}/migration.yaml",
    "monitor.yaml": "monitors/retail_kpi_drift.monitor.yaml",
    "pack.yaml": "packs/retail-ecommerce/pack.yaml",
    "pack-check.order_lines_sum_equals_order_total.yaml": (
        "packs/retail-ecommerce/checks/order_lines_sum_equals_order_total.yaml"
    ),
    "parity-profile.retail_sales.yaml": "packs/retail-ecommerce/parity-profiles/retail_sales.yaml",
    "pipeline.yaml": "pipelines/retail_daily.pipeline.yaml",
    "plan.yaml": "inventory/plan.yaml",
    "platform-profile.databricks.yaml": "platforms/databricks/profile.yaml",
    "products/legacy.retail.salesdb-exports.odps.yaml": (
        "catalog/products/legacy/legacy.retail.salesdb-exports.odps.yaml"
    ),
    "products/target.retail.revenue-reporting.odps.yaml": (
        "catalog/products/target/target.retail.revenue-reporting.odps.yaml"
    ),
    "recon.l2.yaml": "reconciliations/retail/l2_monthly_net_revenue.recon.yaml",
    "recon.l4.yaml": "reconciliations/retail/finance_close.recon.yaml",
    "refdata-approval.yaml": "reference_data/telco/recharge_channel_map.approval.yaml",
    "refdata.yaml": "reference_data/telco/recharge_channel_map.refdata.yaml",
    "report.yaml": "reports/retail/monthly_net_revenue.report.yaml",
    "resources.dev.yaml": "infrastructure/dev/retail.resources.yaml",
    "signoff.G4.yaml": f"{MIGRATION}/signoffs/G4.yaml",
    "transform.mart.monthly_net_revenue.sql": "transforms/mart/retail/mart_monthly_net_revenue.sql",
    "transform.mart.monthly_net_revenue.yaml": (
        "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
    ),
    "transform.staging.orders.sql": "transforms/staging/sales/stg_salesdb__sales_order.sql",
    "transform.staging.orders.yaml": (
        "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml"
    ),
    "typemap.databricks.yaml": "platforms/databricks/typemap.yaml",
    "standards.yaml": "standards/standards.yaml",
    "waivers.yaml": "standards/waivers.yaml",
    "wave.yaml": "waves/wave-1.yaml",
    "workbook-bundle.yaml": f"{MIGRATION}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml",
}

# Several files in one. Each document starts with `# <target path>`.
COLLECTIONS = {
    "governance.yaml": (
        "governance/roles.yaml",
        "governance/principals.yaml",
        "governance/approval_matrix.yaml",
        "governance/legal_holds.yaml",
        "governance/policies/classification.yaml",
        "governance/policies/access.yaml",
        "governance/policies/retention.yaml",
        "governance/policies/residency.yaml",
        "governance/policies/ai_usage.yaml",
        "governance/policies/change.yaml",
        "governance/policies/purposes.yaml",
    ),
    "standards-rules.yaml": ("standards/rules/naming.yaml", "standards/rules/parity.yaml"),
}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_every_example_is_in_a_table(repo_root: Path) -> None:
    folder = repo_root / "docs" / "examples"
    found = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    assert found - {"README.md"} == set(COPIES) | set(COLLECTIONS)


@pytest.mark.parametrize(("source", "target"), COPIES.items())
def test_copy_equals_its_example(repo_root: Path, examples: Path, source: str, target: str) -> None:
    assert read(examples / target) == read(repo_root / "docs" / "examples" / source)


@pytest.mark.parametrize(("source", "targets"), COLLECTIONS.items())
def test_collection_equals_its_files(
    repo_root: Path, examples: Path, source: str, targets: tuple[str, ...]
) -> None:
    comment, *documents = read(repo_root / "docs" / "examples" / source).split("\n---\n")
    assert all(line.startswith("#") for line in comment.splitlines())
    assert [document.split()[1] for document in documents] == list(targets)
    for document, target in zip(documents, targets, strict=True):
        assert document.startswith(f"# {target}")
        assert document.rstrip("\n") == read(examples / target).rstrip("\n"), target


def recorded_hashes(value: Any) -> Iterator[tuple[str, str]]:
    """Yield (path, sha256) pairs at any depth."""
    if isinstance(value, dict):
        if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
            yield value["path"], value["sha256"]
        if "definition_file" in value:
            yield f"{MIGRATION}/{value['definition_file']}", value["definition_sha256"]
        for item in value.values():
            yield from recorded_hashes(item)
    elif isinstance(value, list):
        for item in value:
            yield from recorded_hashes(item)


def test_recorded_hashes_of_existing_files_are_real(examples: Path) -> None:
    checked = set()
    for path in sorted(p for p in examples.rglob("*") if p.suffix in {".yaml", ".json"}):
        load = json.loads if path.suffix == ".json" else YAML(typ="safe", pure=True).load
        for name, recorded in recorded_hashes(load(read(path))):
            if (examples / name).exists():
                real = hashlib.sha256((examples / name).read_bytes()).hexdigest()
                assert recorded == real, f"{path.relative_to(examples)} records an old hash: {name}"
                checked.add(name)
    assert checked == {
        "catalog/contracts/reference/ref.telco.recharge_channel_map.odcs.yaml",
        "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml",
        f"{MIGRATION}/analysis.md",
        f"{MIGRATION}/evidence/summary.json",
        f"{MIGRATION}/legacy/vw_ExportMonthlyRevenue.sql",
        # The data owner signed the figure in G2 (REC-003, `reconciliation`).
        "reconciliations/control_figures/finance_close/2026-02.yaml",
        "reference_data/telco/recharge_channel_map.csv",
        "reference_data/telco/recharge_channel_map.refdata.yaml",
    }


def test_the_approved_version_of_the_reference_table_is_real(examples: Path) -> None:
    record = YAML(typ="safe", pure=True).load(read(examples / COPIES["refdata-approval.yaml"]))
    files = {item["path"] for item in record["approvals"][0]["evidence"]}
    assert record["change"]["to"] == digest_of({f: (examples / f).read_bytes() for f in files})
