"""`implemented` needs evidence that verify ran on the current inputs (SPEC 9, `verify-pipeline`).

The example project has a `summary.json` written by hand, whose `hashes.inputs` is made up, so it
is never the evidence of the files as they are. The positive case, evidence that `harness verify`
wrote, is in `tests/conformance/verify/test_verify_ret001.py`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from git_repo import EVIDENCE, FOLDER, MANIFEST, put_at_state
from harness.core.lifecycle import blockers
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.core.verify.scope import REQUIRED, inputs_hash

PENDING_TEXT = "until `verify-pipeline` is solved"


def reasons(root: Path, to: str) -> list[str]:
    project = Project.load(root)
    manifest = find_migration(project, "RET-001")
    return blockers(project, manifest, to, gates=lambda *_: None)


def about_verify(found: list[str]) -> list[str]:
    return [r for r in found if "verify" in r.lower() or "summary.json" in r]


def test_implemented_is_no_longer_a_criterion_nobody_checks(project: Path) -> None:
    put_at_state(project, "specified")
    found = reasons(project, "implemented")
    assert not [r for r in found if PENDING_TEXT in r], found


def test_implemented_is_blocked_without_summary_json(project: Path) -> None:
    put_at_state(project, "specified")
    (project / EVIDENCE).unlink()
    assert about_verify(reasons(project, "implemented")), "nothing says that verify must run"


def test_implemented_is_blocked_by_evidence_of_other_inputs(project: Path) -> None:
    put_at_state(project, "specified")
    assert (project / EVIDENCE).is_file()
    assert about_verify(reasons(project, "implemented")), "a made-up inputs hash was accepted"


def test_implemented_is_blocked_by_evidence_that_does_not_parse(project: Path) -> None:
    put_at_state(project, "specified")
    (project / EVIDENCE).write_text("{not json", encoding="utf-8")
    assert about_verify(reasons(project, "implemented"))


def test_verified_stays_pending_and_names_the_steps_that_are_missing(project: Path) -> None:
    """V8 runs since `semantic-layer`; V10 to V12 still belong to another problem."""
    put_at_state(project, "implemented")
    text = "\n".join(reasons(project, "verified"))
    assert "V10" in text, text
    assert "agent-runtime" in text, text
    assert "semantic-layer" not in text, text
    assert "report-layer" not in text, text


# --- review fixes (spec-guardian, 2026-12-22): which evidence counts, what the hash covers --------


def current_evidence(root: Path, statuses: dict[str, str]) -> None:
    """Rewrite the example summary with the current inputs hash and the given step statuses."""
    project = Project.load(root)
    manifest = find_migration(project, "RET-001")
    data = json.loads((root / EVIDENCE).read_text("utf-8"))
    data["hashes"]["inputs"] = inputs_hash(project, manifest)
    data["steps"] = [
        {"id": step, "name": step, "status": status, "findings": [], "duration_ms": 0}
        for step, status in statuses.items()
    ]
    (root / EVIDENCE).write_text(json.dumps(data), encoding="utf-8")


def test_a_green_run_of_v1_to_v7_on_the_current_files_opens_implemented(project: Path) -> None:
    put_at_state(project, "specified")
    current_evidence(project, dict.fromkeys(REQUIRED, "pass"))
    assert about_verify(reasons(project, "implemented")) == []


@pytest.mark.parametrize(
    ("step", "status"), [("V6", "fail"), ("V5b", "skipped"), ("V1", "skipped"), ("V7", "fail")]
)
def test_a_run_that_failed_or_skipped_a_step_keeps_implemented_closed(
    project: Path, step: str, status: str
) -> None:
    """Q-060: `--steps V12` or a failing run is no evidence that the mart works."""
    put_at_state(project, "specified")
    current_evidence(project, {**dict.fromkeys(REQUIRED, "pass"), step: status})
    found = about_verify(reasons(project, "implemented"))
    assert found and step in found[0], found


def test_a_run_without_the_steps_keeps_implemented_closed(project: Path) -> None:
    put_at_state(project, "specified")
    current_evidence(project, {"V12": "pass"})
    assert about_verify(reasons(project, "implemented"))


def test_sign_off_records_and_state_steps_keep_the_evidence_current(project: Path) -> None:
    """Requesting G3 or moving a state must not make the evidence stale (SPEC 27.2)."""
    put_at_state(project, "specified")
    before = hash_of(project)
    signoffs = project / FOLDER / "signoffs"
    signoffs.mkdir(exist_ok=True)
    (signoffs / "G3.yaml").write_text("gate: G3\nmigration: RET-001\n", encoding="utf-8")
    put_at_state(project, "ingestion_ready")  # changes `status` and drops `history` entries
    assert (project / MANIFEST).read_text("utf-8").count("status: ingestion_ready") == 1
    assert hash_of(project) == before


def test_a_change_to_a_manifest_block_makes_the_evidence_stale(project: Path) -> None:
    put_at_state(project, "specified")
    before = hash_of(project)
    text = (project / MANIFEST).read_text("utf-8")
    assert text.count("priority: high") == 1
    (project / MANIFEST).write_text(text.replace("priority: high", "priority: low"), "utf-8")
    assert hash_of(project) != before


def hash_of(root: Path) -> str:
    project = Project.load(root)
    return inputs_hash(project, find_migration(project, "RET-001"))
