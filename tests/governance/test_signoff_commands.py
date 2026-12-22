"""`harness signoff request|record|status` details: drafts, waves, conditions, JSON and exit codes.

Exit codes: 0 pass, 1 check failed, 2 configuration or usage (AGENTS.md). Profile `solo` without
Git: these commands judge records but do not need a signature to write them.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    ANALYSIS,
    SOLO_EMAIL,
    append,
    audit,
    harness,
    make_key,
    make_solo,
    record,
    record_file,
    replace_text,
    statuses,
)

from git_repo import FOLDER, isolate, put_at_state

G2_FILES = {
    "catalog/contracts/system/sys.sales.sales_order.odcs.yaml",
    "catalog/contracts/landing/land.sales.sales_order.odcs.yaml",
    "catalog/contracts/input/in.sales.orders.odcs.yaml",
    "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml",
    "ingestion/salesdb/sales_order.ingest.yaml",
    "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml",
    "transforms/staging/sales/stg_salesdb__sales_order.sql",
    "reconciliations/retail/l2_monthly_net_revenue.recon.yaml",
    "reconciliations/retail/finance_close.recon.yaml",
}
FIGURES = "reconciliations/control_figures/finance_close/2026-02.yaml"
WAVE = "waves/wave-1.yaml"
BUNDLE = "build/signoff/RET-001/G1/review.md"
ADD_LATER = "Files beyond the gate's default evidence count only once an approver adds them"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Path:
    folder = tmp_path_factory.mktemp("commands")
    root = Path(shutil.copytree(examples, folder / "base"))
    make_solo(root, make_key(folder, "signoff"))
    put_at_state(root, "extracted")
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


def request(root: Path, gate: str = "G1", *more: str, code: int = 0) -> Any:
    return harness(
        root, "signoff", "request", "RET-001", gate, "--by", SOLO_EMAIL, *more, code=code
    ).data


def decide(
    root: Path, role: str, decision: str = "approve", *more: str, code: int = 0, gate: str = "G1"
) -> str:
    args = ("--role", role, "--decision", decision, "--by", SOLO_EMAIL, *more)
    return harness(root, "signoff", "record", "RET-001", gate, *args, code=code).message


def digest(root: Path, path: str) -> str:
    return hashlib.sha256((root / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


# --- request --------------------------------------------------------------------------------------


def test_request_writes_a_draft_and_a_bundle(root: Path) -> None:
    data = request(root)
    assert set(data) == {"bundle", "profile", "records"}
    assert (data["bundle"], data["profile"]) == ("build/signoff/RET-001/G1/review.md", "solo")
    (item,) = data["records"]
    assert set(item) == {"id", "gate", "path", "roles", "evidence"}
    assert (item["id"], item["gate"], item["path"]) == (
        "RET-001",
        "G1",
        f"{FOLDER}/signoffs/G1.yaml",
    )
    assert set(item["roles"]) == {"data_owner", "sme"}
    draft = record(root, "G1")
    assert draft["approvals"] == []
    assert draft["status"] == "pending"
    assert draft["governance_profile"] == "solo"
    assert draft["review_bundle"] == "build/signoff/RET-001/G1/"
    bundle = (root / "build/signoff/RET-001/G1/review.md").read_text(encoding="utf-8")
    for evidence in item["evidence"]:
        assert evidence["path"] in bundle
        assert evidence["sha256"] == digest(root, evidence["path"])
        assert evidence["sha256"] in bundle
    line = audit(root)[-1]
    assert (line["event"], line["migration"], line["gate"], line["by"]) == (
        "signoff_requested",
        "RET-001",
        "G1",
        SOLO_EMAIL,
    )


def test_g2_reviews_the_ingestion_and_specification_files(root: Path) -> None:
    """SPEC 27.1: sys/land/in/mart contracts, ingestion specs, staging, recon specs, figures."""
    (item,) = request(root, "G2")["records"]
    paths = {evidence["path"] for evidence in item["evidence"]}
    assert paths >= G2_FILES


def test_g2_reviews_the_control_figures_its_recons_name(root: Path) -> None:
    """SPEC 27.1 lists control figures as G2 material; the L4 recon names this file."""
    (item,) = request(root, "G2")["records"]
    assert FIGURES in {evidence["path"] for evidence in item["evidence"]}


def test_extra_evidence_is_listed(root: Path) -> None:
    (item,) = request(root, "G1", "--evidence", "waves/wave-1.yaml")["records"]
    assert "waves/wave-1.yaml" in {evidence["path"] for evidence in item["evidence"]}


def test_bundle_tells_how_extra_evidence_comes_to_count(root: Path) -> None:
    """The record has no field for draft evidence: an approver adds the extra file."""
    request(root, "G1", "--evidence", WAVE)
    bundle = (root / BUNDLE).read_text(encoding="utf-8")
    (line,) = [line for line in bundle.splitlines() if ADD_LATER in line]
    assert f"`harness signoff record ... --evidence {WAVE}`" in line
    assert "Later approvals then cover them too." in line
    assert record(root, "G1")["approvals"] == []


def test_bundle_without_extra_evidence_has_no_such_paragraph(root: Path) -> None:
    request(root, "G1")
    bundle = (root / BUNDLE).read_text(encoding="utf-8")
    assert ADD_LATER not in bundle
    assert "--evidence" not in bundle


@pytest.mark.parametrize("path", ["no/such/file.md", "../outside.md", "/etc/hostname"])
def test_evidence_outside_the_project_is_refused(root: Path, path: str) -> None:
    request(root, "G1", "--evidence", path, code=2)


def test_request_refuses_an_existing_pending_record(root: Path) -> None:
    request(root)
    decide(root, "data_owner")
    before = record_file(root, "G1").read_bytes()
    request(root, code=1)
    assert record_file(root, "G1").read_bytes() == before


def test_request_refuses_an_approved_record(root: Path) -> None:
    request(root)
    decide(root, "data_owner")
    decide(root, "sme")
    before = record_file(root, "G1").read_bytes()
    request(root, code=1)
    assert record_file(root, "G1").read_bytes() == before


def test_request_replaces_an_invalidated_record(root: Path) -> None:
    request(root)
    decide(root, "data_owner")
    decide(root, "sme")
    append(root, ANALYSIS)
    request(root)
    assert record(root, "G1")["approvals"] == []


def test_request_replaces_a_rejected_record(root: Path) -> None:
    request(root)
    decide(root, "data_owner", "reject")
    request(root)
    assert record(root, "G1")["approvals"] == []


def test_wave_request_writes_one_bundle_and_a_record_per_member(root: Path) -> None:
    second = root / "migrations/RET-002-weekly-net-revenue"
    shutil.copytree(root / FOLDER, second)
    replace_text(
        root,
        "migrations/RET-002-weekly-net-revenue/migration.yaml",
        "\nid: RET-001\n",
        "\nid: RET-002\n",
    )
    replace_text(
        root, "waves/wave-1.yaml", "migrations: [RET-001]", "migrations: [RET-001, RET-002]"
    )
    run = harness(
        root, "signoff", "request", "--wave", "wave-1", "--gate", "G1", "--by", SOLO_EMAIL
    )
    data = run.data
    assert data["bundle"] == "build/signoff/wave-1/G1/review.md"
    assert [item["id"] for item in data["records"]] == ["RET-001", "RET-002"]
    assert record(root, "G1")["migration"] == "RET-001"
    other = second / "signoffs/G1.yaml"
    assert other.is_file()
    bundle = (root / data["bundle"]).read_text(encoding="utf-8")
    assert "RET-001" in bundle
    assert "RET-002" in bundle
    assert not (root / "build/signoff/RET-001/G1/review.md").exists()


@pytest.mark.parametrize(
    "args",
    [
        ("--wave", "wave-1"),
        ("RET-001", "--wave", "wave-1", "--gate", "G1"),
        ("--wave", "no-such-wave", "--gate", "G1"),
        ("RET-001",),
        ("RET-001", "G9"),
        ("RET-999", "G1"),
    ],
    ids=["no-gate", "id-and-wave", "unknown-wave", "no-gate-for-id", "unknown-gate", "unknown-id"],
)
def test_request_usage_errors_exit_2(root: Path, args: tuple[str, ...]) -> None:
    harness(root, "signoff", "request", *args, "--by", SOLO_EMAIL, code=2)


# --- record ---------------------------------------------------------------------------------------


def test_record_json_shape_and_audit(root: Path) -> None:
    request(root)
    data = harness(
        root,
        "signoff",
        "record",
        "RET-001",
        "G1",
        "--role",
        "data_owner",
        "--decision",
        "approve",
        "--by",
        SOLO_EMAIL,
    ).data
    assert set(data) == {"id", "gate", "path", "status", "valid", "problems", "changed"}
    assert (data["id"], data["gate"], data["status"], data["valid"]) == (
        "RET-001",
        "G1",
        "pending",
        False,
    )
    line = audit(root)[-1]
    assert {
        key: line[key] for key in ("event", "migration", "gate", "role", "decision", "status", "by")
    } == {
        "event": "signoff_recorded",
        "migration": "RET-001",
        "gate": "G1",
        "role": "data_owner",
        "decision": "approve",
        "status": "pending",
        "by": SOLO_EMAIL,
    }


def test_approve_with_conditions_needs_a_condition(root: Path) -> None:
    """Interface: exit 1 when `approve_with_conditions` has no condition."""
    request(root)
    before = record_file(root, "G1").read_bytes()
    decide(root, "data_owner", "approve_with_conditions", code=1)
    assert record_file(root, "G1").read_bytes() == before


def test_conditions_get_numbered_ids(root: Path) -> None:
    request(root)
    decide(
        root,
        "data_owner",
        "approve_with_conditions",
        "--condition",
        "First check|2027-01-15",
        "--condition",
        "Second check|2027-02-01",
    )
    decide(root, "sme", "approve_with_conditions", "--condition", "Third check|2027-03-01")
    ids = [c["id"] for item in record(root, "G1")["approvals"] for c in item["conditions"]]
    assert ids == ["G1-C1", "G1-C2", "G1-C3"]
    assert record(root, "G1")["status"] == "approved_with_open_conditions"


@pytest.mark.parametrize("condition", ["no due date", "text|2027-02-30"])
def test_malformed_condition_exits_2(root: Path, condition: str) -> None:
    request(root)
    decide(root, "data_owner", "approve_with_conditions", "--condition", condition, code=2)


def test_record_needs_a_request(root: Path) -> None:
    decide(root, "data_owner", code=1)
    assert not record_file(root, "G1").exists()


def test_role_outside_the_gate_is_refused(root: Path) -> None:
    request(root)
    decide(root, "platform_owner", code=1)


def test_somebody_else_than_the_solo_principal_is_refused(root: Path) -> None:
    request(root)
    args = ("--role", "sme", "--decision", "approve", "--by", "other.person@example.com")
    harness(root, "signoff", "record", "RET-001", "G1", *args, code=1)
    assert record(root, "G1")["approvals"] == []


def test_unknown_decision_exits_2(root: Path) -> None:
    request(root)
    decide(root, "sme", "maybe", code=2)


def test_a_second_decision_replaces_the_first(root: Path) -> None:
    request(root)
    decide(root, "sme", "reject")
    decide(root, "sme")
    (item,) = record(root, "G1")["approvals"]
    assert item["decision"] == "approve"


def test_extra_evidence_of_one_approver_is_reviewed_by_the_next(root: Path) -> None:
    request(root)
    decide(root, "data_owner", "approve", "--evidence", "waves/wave-1.yaml")
    decide(root, "sme")
    for item in record(root, "G1")["approvals"]:
        assert "waves/wave-1.yaml" in {e["path"] for e in item["evidence"]}


def test_extra_evidence_added_by_the_first_approver_binds_the_record(root: Path) -> None:
    """Asked for at request time, added by the first approver: both cover it, a change counts."""
    request(root, "G1", "--evidence", WAVE)
    decide(root, "data_owner", "approve", "--evidence", WAVE)
    decide(root, "sme")
    for item in record(root, "G1")["approvals"]:
        (wave,) = [e for e in item["evidence"] if e["path"] == WAVE]
        assert wave["sha256"] == digest(root, WAVE)
    assert record(root, "G1")["status"] == "approved"
    assert statuses(root)["G1"]["changed"] == []

    append(root, WAVE, "\n# One more synthetic line.\n")
    row = statuses(root)["G1"]
    assert (row["status"], row["valid"]) == ("invalidated", False)
    assert row["changed"] == [WAVE]
    assert any(WAVE in problem for problem in row["problems"])


# --- status ---------------------------------------------------------------------------------------


def test_status_exits_0_with_invalid_records(root: Path) -> None:
    request(root)
    decide(root, "data_owner", "reject")
    run = harness(root, "signoff", "status")
    (row,) = run.data["migrations"]
    assert set(row) == {"id", "state", "signoffs"}
    (item,) = row["signoffs"]
    assert set(item) == {"gate", "path", "status", "valid", "problems", "changed"}
    assert (item["status"], item["valid"]) == ("rejected", False)


def test_status_of_an_unknown_migration_exits_2(root: Path) -> None:
    harness(root, "signoff", "status", "RET-999", code=2)


def test_check_without_changes_exits_0(root: Path) -> None:
    assert harness(root, "signoff", "check").data == {"regressions": []}


def test_close_by_somebody_else_is_refused(root: Path) -> None:
    request(root)
    decide(root, "data_owner", "approve_with_conditions", "--condition", "Check totals|2027-01-15")
    before = record_file(root, "G1").read_bytes()
    args = ("signoff", "close", "RET-001", "G1", "G1-C1", "--by", "other.person@example.com")
    harness(root, *args, code=1)
    assert record_file(root, "G1").read_bytes() == before
