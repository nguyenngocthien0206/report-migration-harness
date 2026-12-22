"""`implemented` needs evidence that verify ran on the current inputs (SPEC 9, `verify-pipeline`).

The example project has a `summary.json` written by hand, whose `hashes.inputs` is made up, so it
is never the evidence of the files as they are. The positive case, evidence that `harness verify`
wrote, is in `tests/conformance/verify/test_verify_ret001.py`.
"""

from __future__ import annotations

from pathlib import Path

from git_repo import EVIDENCE, put_at_state
from harness.core.lifecycle import blockers
from harness.core.oracle import find_migration
from harness.core.project import Project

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
    put_at_state(project, "implemented")
    text = "\n".join(reasons(project, "verified"))
    assert "V8" in text, text
    assert "semantic-layer" in text, text
