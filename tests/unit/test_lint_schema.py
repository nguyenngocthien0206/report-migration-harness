"""Schema failures carry the rule of their kind, the wrong value and the line."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.config import load_config
from harness.core.lint import lint
from harness.errors import ConfigError

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MIGRATION = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{MIGRATION}/migration.yaml"
INGEST = "ingestion/salesdb/sales_order.ingest.yaml"
TRANSFORM = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
PRODUCT = "catalog/products/target/target.retail.revenue-reporting.odps.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"
WORKBOOK = f"{MIGRATION}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml"
VBA = "vba: {detected: false}"
EXPORT = f'{{path: inventory/sources/workbooks/a.xlsm.vba/Module1.bas, sha256: "{"1" * 64}"}}'
MODULE = "{module: Module1, procedures: [Clean], operations: [delete_rows]}"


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


PIPELINE = "pipelines/retail_daily.pipeline.yaml"
MATRIX = "governance/approval_matrix.yaml"
CRON = 'cron: "15 6 * * *"'
RECON = "reconciliations/retail/finance_close.recon.yaml"
G4 = f"{MIGRATION}/signoffs/G4.yaml"


@pytest.mark.parametrize(
    ("file", "old", "new", "rule", "text"),
    [
        (PIPELINE, '"Asia/Ho_Chi_Minh"', '"Mars/Base"', "V2/schema", "Mars/Base"),
        (RECON, "level: L4", "level: L0", "V2/schema", "rec.l4"),
        (TRANSFORM, "layer: mart", "layer: staging", "TRF-001", "tr.mart"),
        (TRANSFORM, "contract: mart.retail.monthly_net_revenue",
         "contract: sys.sales.sales_order", "TRF-001", "sys.sales.sales_order"),
        (TRANSFORM, "orders: in.sales.orders", "orders: tr.mart.retail.monthly_net_revenue",
         "TRF-001", "its own output"),
        (MATRIX, "G3: {any_of: [migration_lead]}", "G3: {}", "V2/schema", "any_of"),
        (MANIFEST, "disposition: delivery", "disposition: retire", "V2/schema", "delivery"),
        ("waves/wave-1.yaml", '"2027-01-15"', '"2027-13-01"', "V2/schema", "2027-13-01"),
    ],
)  # fmt: skip
def test_value_that_contradicts_another_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, rule: str, text: str
) -> None:
    edit(file, old, new)
    expect_finding(file, rule, text)


@pytest.mark.parametrize("cron", ["a b c d e", "0 6 * *", "0 6 * * MONDAY"])
def test_impossible_cron_is_reported(edit: Edit, expect_finding: Expect, cron: str) -> None:
    edit(PIPELINE, CRON, f'cron: "{cron}"')
    expect_finding(PIPELINE, "V2/schema", "cron")


@pytest.mark.parametrize("cron", ["*/15 0-6,12 1 JAN MON-FRI", "0 6 L * 5#3"])
def test_usual_cron_forms_are_accepted(project: Path, edit: Edit, cron: str) -> None:
    edit(PIPELINE, CRON, f'cron: "{cron}"')
    assert lint(project).passed


def rewrite(file: Path, change: Callable[[dict[str, Any]], None]) -> None:
    data = YAML(typ="safe", pure=True).load(file.read_text(encoding="utf-8"))
    change(data)
    file.write_text(json.dumps(data, default=str), encoding="utf-8")


def test_presentation_may_only_be_empty_before_the_analysis(
    project: Path, expect_finding: Expect
) -> None:
    rewrite(project / MANIFEST, lambda data: data.update(presentation=[]))
    expect_finding(MANIFEST, "V2/schema", "presentation")


def test_uat_against_a_workbook_needs_its_description(
    project: Path, expect_finding: Expect
) -> None:
    def change(data: dict[str, Any]) -> None:
        data["legacy"]["oracle"].pop("workbook_snapshot", None)
        data["uat"]["cases"][0]["compare_with"] = "workbook_snapshot"

    rewrite(project / MANIFEST, change)
    expect_finding(MANIFEST, "V2/schema", "legacy.oracle.workbook_snapshot")


def test_approval_with_conditions_names_them(project: Path, expect_finding: Expect) -> None:
    def change(data: dict[str, Any]) -> None:
        for approval in data["approvals"]:
            if approval["decision"] == "approve_with_conditions":
                approval["conditions"] = []

    rewrite(project / G4, change)
    expect_finding(G4, "SGN-001", "at least one condition")


URL = 'default_url: "duckdb:///.local/legacy/bssdb.duckdb"'


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (URL, 'default_url: "postgresql://user:hunter2@host/db"'),
        (URL, 'default_url: "postgresql://host/db?user=a&password=hunter2"'),
        ("url_secret_ref: BSSDB_URL", 'url_secret_ref: "postgresql://user:hunter2@host/db"'),
        ("bssdb:   {type: database,",
         'other: {type: file, location: "sftp://user:hunter2@host/x"}\n'
         "  bssdb:   {type: database,"),
        ("bssdb:   {type: database,",
         'other: {type: api, base_url: "https://user:hunter2@api.example.com"}\n'
         "  bssdb:   {type: database,"),
        ("\nsandbox:", "\ncatalog: {datahub: {token: hunter2}}\nsandbox:"),
    ],
)  # fmt: skip
def test_credentials_are_refused_and_never_shown(
    project: Path, edit: Edit, old: str, new: str
) -> None:
    edit("harness.yaml", old, new)
    report = lint(project)
    assert not report.passed
    assert "hunter2" not in repr(report)
    with pytest.raises(ConfigError) as error:
        load_config(project, {})
    assert "hunter2" not in str(error.value)


@pytest.mark.parametrize(
    "vba",
    [
        "{detected: true}",
        f"{{detected: true, exports: [{EXPORT}]}}",
        f"{{detected: true, exports: [{EXPORT}], modules: [{MODULE}]}}",
    ],
)
def test_detected_vba_is_accepted_with_and_without_exports(
    project: Path, edit: Edit, vba: str
) -> None:
    edit(WORKBOOK, VBA, f"vba: {vba}")
    assert [f for f in lint(project).findings if f.location.startswith(WORKBOOK)] == []


@pytest.mark.parametrize(
    ("vba", "text"),
    [
        ("{}", "detected"),
        # The list from before D-049 could not tell "no VBA" from "not exported".
        ("[]", "vba"),
        (f"{{detected: false, exports: [{EXPORT}]}}", "detected"),
        (f"{{detected: false, exports: [{EXPORT}], modules: [{MODULE}]}}", "detected"),
        # Modules come only from exported text, never from the workbook.
        (f"{{detected: true, modules: [{MODULE}]}}", "exports"),
        (f"{{detected: true, exports: [{EXPORT.replace('1' * 64, 'abc')}]}}", "sha256"),
    ],
)
def test_vba_that_contradicts_itself_is_reported(
    edit: Edit, expect_finding: Expect, vba: str, text: str
) -> None:
    edit(WORKBOOK, VBA, f"vba: {vba}")
    expect_finding(WORKBOOK, "V2/schema", text)
