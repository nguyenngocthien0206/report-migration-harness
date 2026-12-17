"""Schema failures carry the rule of their kind, the wrong value and the line."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MIGRATION = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{MIGRATION}/migration.yaml"
INGEST = "ingestion/salesdb/sales_order.ingest.yaml"
TRANSFORM = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
PRODUCT = "catalog/products/target/target.retail.revenue-reporting.odps.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"


@pytest.mark.parametrize(
    ("file", "old", "new", "rule", "text"),
    [
        (CONTRACT, "apiVersion: v3.2.0", "apiVersion: v9.9.9", "CON-001", "v9.9.9"),
        # The vendored schema accepts older versions, SPEC 5.1 and 5.2 do not.
        (CONTRACT, "apiVersion: v3.2.0", "apiVersion: v3.1.0", "CON-001", "v3.2.0"),
        (PRODUCT, "apiVersion: v1.1.0", "apiVersion: v1.0.0", "PRD-001", "v1.1.0"),
        (CONTRACT, "ordered_at, logicalType: timestamp", "ordered_at, logicalType: datetime",
         "CON-001", "datetime"),
        (INGEST, "mode: incremental ", "mode: streaming ", "ING-001", "streaming"),
        (TRANSFORM, "materialization: table", "materialization: tabel", "TRF-001", "tabel"),
        ("packs/retail-ecommerce/pack.yaml", "status: stable", "status: done",
         "PCK-001", "done"),
        (f"{MIGRATION}/signoffs/G4.yaml", "decision: approve_with_conditions",
         "decision: perhaps", "SGN-001", "perhaps"),
        (MANIFEST, "\nstatus: approved", "\nstatus: finished", "V2/schema", "finished"),
        (MANIFEST, "mode: emulated", "mode: guessed", "V2/schema", "guessed"),
        (MANIFEST, "max_rows: 200000", "max_rows: many", "V2/schema", "max_rows"),
        (MANIFEST, "abs_tolerance: 1\n", "abs_tolerance: -1\n", "V2/schema", "abs_tolerance"),
        ("harness.yaml", "read_only: true, dialect: tsql}\n  bssdb",
         "read_only: maybe, dialect: tsql}\n  bssdb", "V2/schema", "read_only"),
        (DELIVERY, "channel: share_folder ", "channel: pigeon ", "V2/schema", "pigeon"),
        (DELIVERY, "recipients: [group:retail-region-managers,",
         "recipients: [someone@example.com,", "V2/schema", "recipients"),
        ("governance/roles.yaml", "profile: enterprise", "profile: hobby",
         "V2/schema", "hobby"),
        ("waves/wave-1.yaml", "migrations: [RET-001]", "migrations: RET-001",
         "V2/schema", "migrations"),
    ],
)  # fmt: skip
def test_wrong_value_is_reported_with_the_rule_of_its_kind(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, rule: str, text: str
) -> None:
    line = edit(file, old, new)
    expect_finding(file, rule, text, line=line)


@pytest.mark.parametrize(
    ("file", "old", "rule", "key"),
    [
        (CONTRACT, "version: 1.0.0\n", "CON-001", "version"),
        (PRODUCT, "kind: DataProduct\n", "PRD-001", "kind"),
        (INGEST, "  strategy: merge                       # append | replace | merge | scd2\n",
         "ING-001", "strategy"),
        (TRANSFORM, "materialization: table\n", "TRF-001", "materialization"),
        ("packs/telco/pack.yaml", "version: 1.0.0\n", "PCK-001", "version"),
        (f"{MIGRATION}/signoffs/G3.yaml", "gate: G3\n", "SGN-001", "gate"),
        (MANIFEST, "title: Monthly net revenue by region\n", "V2/schema", "title"),
        (MANIFEST, "\naccepted_differences: []", "V2/schema", "accepted_differences"),
        (DELIVERY, "owner: retail-owner@example.com", "V2/schema", "owner"),
        ("waves/wave-1.yaml", "migrations: [RET-001]\n", "V2/schema", "migrations"),
    ],
)  # fmt: skip
def test_missing_required_field_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, rule: str, key: str
) -> None:
    edit(file, old, "")
    expect_finding(file, rule, key)


def test_two_problems_in_one_file_are_both_reported(
    project: Path, edit: Edit, expect_finding: Expect
) -> None:
    """One run shows everything; nobody should fix a file one finding at a time."""
    first = edit(MANIFEST, "priority: high", "priority: someday")
    second = edit(MANIFEST, "mode: emulated", "mode: guessed")
    expect_finding(MANIFEST, "V2/schema", "someday", line=first)
    expect_finding(MANIFEST, "V2/schema", "guessed", line=second)
