"""Solved when: an artifact in a wrong kind folder fails. Also names that contradict content."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

CONTRACTS = "catalog/contracts"
PRODUCTS = "catalog/products"
MIGRATION = "migrations/RET-001-monthly-net-revenue"
LEGACY_CONTRACT = "legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml"
MART = f"{CONTRACTS}/target/mart.retail.monthly_net_revenue.odcs.yaml"
LAND = f"{CONTRACTS}/landing/land.sales.sales_order.odcs.yaml"
TARGET_PRODUCT = f"{PRODUCTS}/target/target.retail.revenue-reporting.odps.yaml"
FIGURES = "reconciliations/control_figures/finance_close"
STAGING = "transforms/staging/sales/stg_salesdb__sales_order"


def move(project: Path, source: str, target: str) -> None:
    (project / target).parent.mkdir(parents=True, exist_ok=True)
    (project / source).rename(project / target)


@pytest.mark.parametrize(
    ("name", "folder", "wrong"),
    [
        ("sys.sales.sales_order.odcs.yaml", "system", "landing"),
        ("land.sales.sales_order.odcs.yaml", "landing", "system"),
        ("in.sales.orders.odcs.yaml", "input", "target"),
        (LEGACY_CONTRACT, "legacy", "reference"),
        ("mart.retail.monthly_net_revenue.odcs.yaml", "target", "input"),
        ("ref.telco.recharge_channel_map.odcs.yaml", "reference", "legacy"),
    ],
)
def test_contract_in_a_wrong_kind_folder_is_reported(
    project: Path, expect_finding: Expect, name: str, folder: str, wrong: str
) -> None:
    move(project, f"{CONTRACTS}/{folder}/{name}", f"{CONTRACTS}/{wrong}/{name}")
    expect_finding(f"{CONTRACTS}/{wrong}/{name}", "CON-009", name.partition(".")[0])


@pytest.mark.parametrize(
    ("file", "old", "new", "rule", "text"),
    [
        (MART, "    value: mart\n", "    value: in\n", "CON-009", "harness.kind"),
        (LAND, "id: land.sales.sales_order\n", "id: in.sales.sales_order\n", "CON-009", "land"),
        (MART, "id: mart.retail.monthly_net_revenue\n", "id: mart.monthly_net_revenue\n",
         "CON-011", "mart.monthly_net_revenue"),
        (LAND, "id: land.sales.sales_order\n", "id: land.sales.raw.sales_order\n",
         "CON-011", "land.sales.raw.sales_order"),
    ],
)  # fmt: skip
def test_contract_identity_contradicts_its_folder(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, rule: str, text: str
) -> None:
    expect_finding(file, rule, text, line=edit(file, old, new))


def test_contract_without_a_kind_is_reported(edit: Edit, expect_finding: Expect) -> None:
    edit(MART, "  - property: harness.kind\n    value: mart\n", "")
    expect_finding(MART, "CON-009", "harness.kind")


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (f"{PRODUCTS}/legacy/legacy.retail.salesdb-exports.odps.yaml",
         f"{PRODUCTS}/target/legacy.retail.salesdb-exports.odps.yaml"),
        (TARGET_PRODUCT, f"{PRODUCTS}/legacy/target.retail.revenue-reporting.odps.yaml"),
        # `bssdb` is a known system, but not the one this spec reads.
        ("ingestion/salesdb/sales_order.ingest.yaml", "ingestion/bssdb/sales_order.ingest.yaml"),
        (f"{MIGRATION}/signoffs/G3.yaml", f"{MIGRATION}/signoffs/G5.yaml"),
        (f"{FIGURES}/2026-02.yaml", f"{FIGURES}/2026-03.yaml"),
        (f"{FIGURES}/2026-02.yaml", "reconciliations/control_figures/ledger/2026-02.yaml"),
        ("infrastructure/dev/retail.resources.yaml", "infrastructure/uat/retail.resources.yaml"),
        ("packs/retail-ecommerce/metrics/orders_count.yaml",
         "packs/retail-ecommerce/metrics/order_count.yaml"),
    ],
)  # fmt: skip
def test_file_moved_to_a_contradicting_place_is_reported(
    project: Path, expect_finding: Expect, source: str, target: str
) -> None:
    move(project, source, target)
    expect_finding(target, "V2/layout")


@pytest.mark.parametrize(
    ("folder", "renamed", "file"),
    [
        ("packs/telco", "packs/telecom", "pack.yaml"),
        ("platforms/snowflake", "platforms/snowflaky", "profile.yaml"),
        ("platforms/databricks", "platforms/fabric2", "typemap.yaml"),
        (MIGRATION, "migrations/monthly-net-revenue", "migration.yaml"),
        # Starts with the text RET-001, but belongs to another migration.
        (MIGRATION, "migrations/RET-0011-monthly-net-revenue", "migration.yaml"),
    ],
)
def test_renamed_folder_is_reported(
    project: Path, expect_finding: Expect, folder: str, renamed: str, file: str
) -> None:
    move(project, folder, renamed)
    expect_finding(f"{renamed}/{file}", "V2/layout")


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        ("ingestion/salesdb/sales_order.ingest.yaml", "system: salesdb", "system: bssdb"),
        ("platforms/duckdb/profile.yaml", "name: duckdb", "name: snowflake"),
        ("platforms/databricks/typemap.yaml", "platform: databricks", "platform: fabric"),
        ("packs/telco/pack.yaml", "name: telco\n", "name: core\n"),
        (f"{MIGRATION}/signoffs/G3.yaml", "gate: G3", "gate: G5"),
        # Evidence of another migration proves nothing here.
        (f"{MIGRATION}/signoffs/G3.yaml", "migration: RET-001", "migration: RET-002"),
        (f"{FIGURES}/2026-02.yaml", "source: finance_close", "source: ledger"),
        (f"{FIGURES}/2026-02.yaml", 'period: "2026-02"', 'period: "2026-01"'),
        ("infrastructure/dev/retail.resources.yaml", "env: dev", "env: uat"),
        ("packs/retail-ecommerce/metrics/orders_count.yaml", "id: orders_count", "id: orders"),
        (TARGET_PRODUCT, "id: target.retail.revenue-reporting", "id: legacy.retail.reporting"),
    ],
)
def test_content_contradicts_its_path(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str
) -> None:
    expect_finding(file, "V2/layout", line=edit(file, old, new))


def test_transform_in_a_wrong_layer_folder_is_reported(
    project: Path, expect_finding: Expect
) -> None:
    for suffix in ("transform.yaml", "sql"):
        move(project, f"{STAGING}.{suffix}", f"transforms/mart/sales/{Path(STAGING).name}.{suffix}")
    moved = f"transforms/mart/sales/{Path(STAGING).name}.transform.yaml"
    expect_finding(moved, "TRF-003", "staging", "mart", line=3)


def test_layer_that_differs_from_its_folder_is_reported(edit: Edit, expect_finding: Expect) -> None:
    file = f"{STAGING}.transform.yaml"
    line = edit(file, "layer: staging", "layer: intermediate")
    expect_finding(file, "TRF-003", "intermediate", "staging", line=line)


@pytest.mark.parametrize(
    "file",
    [
        "catalog/contracts/bronze/land.sales.other.odcs.yaml",
        "catalog/contracts/landing/land.sales.other.yaml",
        "ingestion/other.ingest.yaml",
        "ingestion/salesdb/other.yaml",
        "reports/other.report.yaml",
        "transforms/gold/retail/other.transform.yaml",
        "governance/policies/other.yaml",
        "waves/wave-2.yml",
        "waves/wave-2.YAML",
    ],
)
def test_file_at_an_unknown_path_is_reported(
    project: Path, expect_finding: Expect, file: str
) -> None:
    (project / file).parent.mkdir(parents=True, exist_ok=True)
    (project / file).write_text("id: other\n", encoding="utf-8")
    expect_finding(file, "V2/layout")
