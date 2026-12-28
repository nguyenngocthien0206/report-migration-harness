"""`implemented` and `verified` need evidence of verify on the current inputs (SPEC 9).

`implemented` needs V1 to V7 (`verify-pipeline`); `verified` needs every step, and the evidence in
Git (`agent-runtime`). G3 stays in front of `verified`, and an agent never passes it.

The example project has a `summary.json` written by hand, whose `hashes.inputs` is made up, so it
is never the evidence of the files as they are. The positive case, evidence that `harness verify`
wrote, is in `tests/conformance/verify/test_verify_ret001.py`.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from git_repo import EVIDENCE, FOLDER, MANIFEST, MART_SQL, GitRepo, isolate, put_at_state
from harness.core.lifecycle import PENDING, blockers, set_state
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.core.verify.scope import REQUIRED, inputs_hash
from harness.core.verify.steps import ORDER
from harness.errors import CheckFailedError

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


# --- `verified` (SPEC 9: "verify (V1 to V14) green, evidence committed") --------------------------

NOW = datetime(2026, 12, 24, 1, tzinfo=UTC)
ALL_GREEN = dict.fromkeys(ORDER, "pass")


@pytest.fixture
def implemented(project: Path, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """The example at `implemented` in a Git repository; nothing says yet that verify ran."""
    isolate(monkeypatch)
    put_at_state(project, "implemented")
    repo = GitRepo(project)
    repo.git("init", "-q", "-b", "main", "--template=")
    repo.commit()
    return repo


def with_evidence(repo: GitRepo, statuses: dict[str, str]) -> None:
    current_evidence(repo.root, statuses)
    repo.commit()


def test_verified_is_no_longer_a_criterion_nobody_checks() -> None:
    assert "verified" not in PENDING


def test_a_green_run_of_every_step_in_git_opens_verified(implemented: GitRepo) -> None:
    with_evidence(implemented, ALL_GREEN)
    assert reasons(implemented.root, "verified") == []


@pytest.mark.parametrize("step", ORDER)
def test_a_skipped_step_keeps_verified_closed_and_is_named(implemented: GitRepo, step: str) -> None:
    """A step that did not run is no proof, whichever it is."""
    with_evidence(implemented, {**ALL_GREEN, step: "skipped"})
    (reason,) = reasons(implemented.root, "verified")
    named = reason.replace(",", " ").replace("`", " ").replace(".", " ").split()
    assert step in named, reason


@pytest.mark.parametrize("step", ["V5b", "V9", "V10", "V12", "V14"])
def test_a_failed_or_missing_step_keeps_verified_closed(implemented: GitRepo, step: str) -> None:
    with_evidence(implemented, {**ALL_GREEN, step: "fail"})
    assert step in "\n".join(reasons(implemented.root, "verified"))
    with_evidence(implemented, {name: "pass" for name in ORDER if name != step})
    assert step in "\n".join(reasons(implemented.root, "verified"))


def test_the_evidence_of_implemented_is_not_enough_for_verified(implemented: GitRepo) -> None:
    with_evidence(implemented, dict.fromkeys(REQUIRED, "pass"))
    assert reasons(implemented.root, "verified")


def test_stale_evidence_keeps_verified_closed(implemented: GitRepo) -> None:
    with_evidence(implemented, ALL_GREEN)
    implemented.edit(MANIFEST, "priority: high", "priority: low")
    implemented.commit()
    assert about_verify(reasons(implemented.root, "verified"))


def test_evidence_that_is_not_committed_keeps_verified_closed(implemented: GitRepo) -> None:
    """The approver of G3 reads what is in Git, not what is on the disk of an agent."""
    current_evidence(implemented.root, ALL_GREEN)
    (reason,) = reasons(implemented.root, "verified")
    assert "evidence" in reason
    assert "commit" in reason
    implemented.commit()
    assert reasons(implemented.root, "verified") == []
    implemented.write(f"{FOLDER}/evidence/parity.md", "a new file that nobody committed\n")
    assert "commit" in "\n".join(reasons(implemented.root, "verified"))


@pytest.mark.parametrize("flag", [None, "--skip-worktree", "--assume-unchanged"])
def test_evidence_of_files_that_are_not_committed_keeps_verified_closed(
    implemented: GitRepo, flag: str | None
) -> None:
    """The evidence is in Git, but the SQL it stands for is not. The index may hide that."""
    if flag is not None:
        implemented.git("update-index", flag, MART_SQL)
    implemented.append(MART_SQL, b"-- not committed\n")
    current_evidence(implemented.root, ALL_GREEN)
    implemented.git("add", EVIDENCE)
    implemented.git("commit", "-q", "-m", "evidence")
    (reason,) = reasons(implemented.root, "verified")
    assert MART_SQL in reason


def test_a_change_elsewhere_that_is_not_committed_does_not_matter(implemented: GitRepo) -> None:
    with_evidence(implemented, ALL_GREEN)
    implemented.write("notes.md", "not part of the migration\n")
    assert reasons(implemented.root, "verified") == []


def test_without_git_the_evidence_is_not_committed(project: Path) -> None:
    put_at_state(project, "implemented")
    current_evidence(project, ALL_GREEN)
    assert "commit" in "\n".join(reasons(project, "verified"))


def test_g3_stays_in_front_of_verified(implemented: GitRepo) -> None:
    with_evidence(implemented, ALL_GREEN)
    project = Project.load(implemented.root)
    manifest = find_migration(project, "RET-001")
    asked: list[str] = []

    def closed(_: object, __: object, gate: str) -> str:
        asked.append(gate)
        return "G3 is not signed"

    assert blockers(project, manifest, "verified", gates=closed) == ["G3 is not signed"]
    assert asked == ["G3"]


def test_an_agent_never_enters_verified(implemented: GitRepo) -> None:
    """Not even with green evidence in Git and an open gate."""
    with_evidence(implemented, ALL_GREEN)
    before = (implemented.root / MANIFEST).read_bytes()
    with pytest.raises(CheckFailedError, match="agent"):
        set_state(
            implemented.root,
            "RET-001",
            "verified",
            by="agent:claude",
            note=None,
            now=NOW,
            gates=lambda *_: None,
        )
    assert (implemented.root / MANIFEST).read_bytes() == before
    set_state(
        implemented.root,
        "RET-001",
        "verified",
        by="retail-owner@example.com",
        note=None,
        now=NOW,
        gates=lambda *_: None,
    )
    assert b"status: verified" in (implemented.root / MANIFEST).read_bytes()
