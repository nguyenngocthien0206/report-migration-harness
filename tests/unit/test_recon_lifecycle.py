"""Reconciliation and the state machine, the gates and the guard (SPEC 9, 25.2, 25.4, 27).

- `ingestion_ready` needs evidence of the current files with V4, L0 and L1 green;
- an open critical break blocks G3, G4 and G5; one that is accepted or resolved does not (owner
  decision 3, 2026-12-24);
- a hand-written recon that replaces a generated one needs the owner (`guard/override`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from git_repo import EVIDENCE, MANIFEST, RECON_L2, Bases, GitRepo, isolate, put_at_state
from harness.core.guard import LABEL, GuardReport, check_changes
from harness.core.lifecycle import blockers
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.core.verify.scope import inputs_hash

L0, L1 = "rec.l0.salesdb.sales_order", "rec.l1.sales.stg_salesdb__sales_order"
L2, L4 = "rec.l2.retail.monthly_net_revenue", "rec.l4.retail.finance_close"
STORE = ".harness/breaks/dev.jsonl"


def reasons(root: Path, to: str) -> list[str]:
    project = Project.load(root)
    return blockers(project, find_migration(project, "RET-001"), to, gates=lambda *_: None)


# --- `ingestion_ready` ----------------------------------------------------------------------------


def write_evidence(
    root: Path, recons: Mapping[str, bool], *, v4: str = "pass", inputs: str | None = None
) -> None:
    """Rewrite the example summary for the current files, with these reconciliations."""
    project = Project.load(root)
    data = json.loads((root / EVIDENCE).read_text(encoding="utf-8"))
    current = inputs_hash(project, find_migration(project, "RET-001"))
    data["hashes"]["inputs"] = inputs or current
    for step in data["steps"]:
        if step["id"] == "V4":
            step["status"] = v4
    data["reconciliation"] = {
        "recons": [
            {
                "id": name,
                "level": name.split(".")[1].upper(),
                "passed": passed,
                "compared": 12,
                "failed": 0 if passed else 2,
            }
            for name, passed in recons.items()
        ]
    }
    (root / EVIDENCE).write_text(json.dumps(data), encoding="utf-8")


GREEN = {L0: True, L1: True}


@pytest.fixture
def analyzed(project: Path) -> Path:
    put_at_state(project, "analyzed")
    return project


def test_ingestion_ready_opens_with_v4_l0_and_l1_green(analyzed: Path) -> None:
    write_evidence(analyzed, GREEN)
    assert reasons(analyzed, "ingestion_ready") == []


def test_ingestion_ready_does_not_wait_for_the_mart(analyzed: Path) -> None:
    """L2 and L4 are about the mart, which comes after this state."""
    write_evidence(analyzed, {**GREEN, L2: False, L4: False})
    assert reasons(analyzed, "ingestion_ready") == []


@pytest.mark.parametrize("name", [L0, L1])
def test_a_failing_l0_or_l1_blocks_ingestion_ready(analyzed: Path, name: str) -> None:
    write_evidence(analyzed, {**GREEN, name: False})
    (reason,) = reasons(analyzed, "ingestion_ready")
    assert name in reason


@pytest.mark.parametrize("name", [L0, L1])
def test_a_level_that_did_not_run_blocks_ingestion_ready(analyzed: Path, name: str) -> None:
    """No result is no green result."""
    write_evidence(analyzed, {key: True for key in GREEN if key != name})
    (reason,) = reasons(analyzed, "ingestion_ready")
    assert name in reason


@pytest.mark.parametrize("status", ["fail", "skipped"])
def test_v4_must_have_passed_for_ingestion_ready(analyzed: Path, status: str) -> None:
    write_evidence(analyzed, GREEN, v4=status)
    (reason,) = reasons(analyzed, "ingestion_ready")
    assert "V4" in reason


def test_evidence_of_other_files_does_not_open_ingestion_ready(analyzed: Path) -> None:
    write_evidence(analyzed, GREEN, inputs="sha256:" + "7" * 64)
    (reason,) = reasons(analyzed, "ingestion_ready")
    assert "harness verify RET-001" in reason


@pytest.mark.parametrize("content", [None, "{not json", "[]", "{}"])
def test_missing_or_broken_evidence_does_not_open_ingestion_ready(
    analyzed: Path, content: str | None
) -> None:
    (analyzed / EVIDENCE).unlink()
    if content is not None:
        (analyzed / EVIDENCE).write_text(content, encoding="utf-8")
    assert any("harness verify" in reason for reason in reasons(analyzed, "ingestion_ready"))


def test_old_evidence_without_reconciliation_does_not_open_ingestion_ready(analyzed: Path) -> None:
    write_evidence(analyzed, GREEN)
    data = json.loads((analyzed / EVIDENCE).read_text(encoding="utf-8"))
    del data["reconciliation"]
    (analyzed / EVIDENCE).write_text(json.dumps(data), encoding="utf-8")
    assert reasons(analyzed, "ingestion_ready")


# --- open critical breaks -------------------------------------------------------------------------

BREAK = "brk-0123456789ab"
START = {"verified": "implemented", "approved": "uat", "cut_over": "shadow"}


def write_break(root: Path, *changes: dict[str, Any]) -> None:
    """Write one break to the store: a line per change, the last one wins."""
    record: dict[str, Any] = {
        "id": BREAK,
        "recon_id": L4,
        "env": "dev",
        "partition": {"report_month": "2026-02", "region": "HN"},
        "measure": "net_revenue",
        "severity": "critical",
        "left": "301250000",
        "right": "301250001",
        "diff": "1",
        "unexplained": "1",
        "fingerprint": "0" * 12,  # of the values, for the store itself
        "first_seen": "2026-12-24T01:00:00Z",
        "opened_at": "2026-12-24T01:00:00Z",
        "last_seen": "2026-12-24T01:00:00Z",
        "occurrences": 1,
        "status": "open",
        "root_cause": None,
        "owner": "retail-owner@example.com",
        "resolution": None,
        "linked_incident": None,
        "accepted_by": [],
    }
    path = root / STORE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for change in changes or ({},):
            record |= change
            stream.write(json.dumps(record) + "\n")


def about_breaks(root: Path, to: str) -> list[str]:
    put_at_state(root, START.get(to, "specified"))
    return [reason for reason in reasons(root, to) if BREAK in reason]


@pytest.mark.parametrize("to", START)
@pytest.mark.parametrize("status", ["open", "investigating", "explained"])
def test_an_open_critical_break_blocks_g3_to_g5(project: Path, to: str, status: str) -> None:
    write_break(project, {"status": status})
    (reason,) = about_breaks(project, to)
    assert L4 in reason


DATA_OWNER = {
    "role": "data_owner",
    "principal": "retail-owner@example.com",
    "at": "2026-12-24T02:00:00Z",
}
ACCEPTED = {
    "status": "accepted",
    "resolution": "Known rounding of the close.",
    "accepted_by": [DATA_OWNER],
}


@pytest.mark.parametrize("to", START)
@pytest.mark.parametrize("change", [ACCEPTED, {"status": "resolved"}], ids=["accepted", "resolved"])
def test_an_accepted_or_resolved_break_blocks_nothing(
    project: Path, to: str, change: dict[str, Any]
) -> None:
    write_break(project, {}, change)
    assert about_breaks(project, to) == []


@pytest.mark.parametrize("to", START)
def test_a_break_that_opened_again_blocks_again(project: Path, to: str) -> None:
    write_break(project, {}, {"status": "resolved"}, {"status": "open", "occurrences": 2})
    assert len(about_breaks(project, to)) == 1


@pytest.mark.parametrize(
    "change",
    [{"severity": "high"}, {"severity": "low"}, {"recon_id": "rec.l4.telco.recharge_close"}],
    ids=["high", "low", "other migration"],
)
def test_other_breaks_do_not_block(project: Path, change: dict[str, Any]) -> None:
    write_break(project, change)
    assert about_breaks(project, "verified") == []


def test_a_critical_break_does_not_stop_the_work_itself(project: Path) -> None:
    """Only gates G3 to G5 wait. The agent must be able to implement the fix."""
    write_break(project)
    assert about_breaks(project, "implemented") == []


# --- a recon that replaces a generated one --------------------------------------------------------


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("recon-guard"))


@pytest.fixture
def repo(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """The example at `inventoried`: no state protects its files yet, so only this rule speaks."""
    isolate(monkeypatch)
    return bases.copy("inventoried", tmp_path / "repo")


def written(name: str) -> str:
    """A valid L1 recon with an id."""
    return f"""\
id: {name}
level: L1
description: Landed orders are in staging. Synthetic.
owner: retail-owner@example.com
severity: high
left: {{ref: land.sales.sales_order}}
right: {{ref: in.sales.orders}}
counts: true
"""


def guard(repo: GitRepo, *labels: str) -> tuple[GuardReport, list[Any]]:
    repo.commit()
    report = check_changes(repo.root, "main", labels)
    return report, [item for item in report.findings if item.rule == "guard/override"]


OVERRIDE = "reconciliations/sales/l1_sales_order.recon.yaml"


def new_override(repo: GitRepo) -> str:
    repo.write(OVERRIDE, written(L1))
    return OVERRIDE


def changed_override(repo: GitRepo) -> str:
    repo.edit(RECON_L2, "abs_tolerance: 3 ", "abs_tolerance: 9 ")
    return RECON_L2


def override_of_a_new_staging(repo: GitRepo) -> str:
    """The branch brings the transform and its recon together: the base knows neither."""
    folder = "transforms/staging/sales/"
    text = (repo.root / folder / "stg_salesdb__sales_order.transform.yaml").read_text("utf-8")
    name = "stg_salesdb__sales_order"
    repo.write(f"{folder}{name}_copy.transform.yaml", text.replace(name, f"{name}_copy"))
    repo.write(OVERRIDE, written(f"{L1}_copy"))
    return OVERRIDE


OVERRIDES: dict[str, Callable[[GitRepo], str]] = {
    "new": new_override,
    "changed": changed_override,
    "of a new staging transform": override_of_a_new_staging,
}


@pytest.mark.parametrize("name", OVERRIDES)
def test_an_override_of_a_generated_recon_needs_the_owner(repo: GitRepo, name: str) -> None:
    path = OVERRIDES[name](repo)
    report, (found,) = guard(repo)
    assert not report.passed
    assert found.severity == "error"
    assert found.location.partition(":")[0] == path
    assert LABEL in found.hint


@pytest.mark.parametrize("name", OVERRIDES)
def test_the_label_approves_an_override(repo: GitRepo, name: str) -> None:
    OVERRIDES[name](repo)
    report, (found,) = guard(repo, LABEL)
    assert found.severity == "warning", "it stays visible"
    assert report.passed, report.findings


def test_a_recon_with_an_id_of_its_own_is_no_override(repo: GitRepo) -> None:
    repo.write(OVERRIDE, written("rec.l1.sales.orders_by_hand"))
    report, found = guard(repo)
    assert found == []
    assert report.passed, report.findings


def test_an_override_that_did_not_change_is_not_reported_again(repo: GitRepo) -> None:
    repo.edit(MANIFEST, "priority: high", "priority: low")
    assert guard(repo)[1] == []
