"""Each gate from G3 on reviews its own part of `evidence/` (SPEC 27.1; note from `signoff`).

G3 reviews what verify wrote: `summary.json` and the files that its steps list as artifacts.
G4 reviews `evidence/uat/**`, G5 `evidence/shadow/**`, G6 `evidence/decommission/**`. A file
that no gate reviews, such as a scratch note, is in no default evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness.core.governance.evidence import default_evidence
from harness.core.oracle import find_migration
from harness.core.project import Project

FOLDER = "migrations/RET-001-monthly-net-revenue"
EVIDENCE = f"{FOLDER}/evidence"
SUMMARY = f"{EVIDENCE}/summary.json"
LISTED = {"V9": ["evidence/parity.md"], "V13": ["evidence/recon.l2.md"]}
FILES = (
    "parity.md",
    "recon.l2.md",
    "scratch.md",
    "uat/case_feb.md",
    "uat/screens/feb.csv",
    "shadow/cycle_1.md",
    "decommission/checklist.md",
)
EXPECTED = {
    "G3": [f"{EVIDENCE}/parity.md", f"{EVIDENCE}/recon.l2.md", SUMMARY],
    "G4": [f"{EVIDENCE}/uat/case_feb.md", f"{EVIDENCE}/uat/screens/feb.csv"],
    "G5": [f"{EVIDENCE}/shadow/cycle_1.md"],
    "G6": [f"{EVIDENCE}/decommission/checklist.md"],
}


def write_evidence(root: Path, listed: dict[str, list[str]] = LISTED) -> None:
    """List artifacts in `summary.json` and write every evidence file of the table above."""
    path = root / SUMMARY
    data = json.loads(path.read_text(encoding="utf-8"))
    for step in data["steps"]:
        step.pop("artifacts", None)
        if step["id"] in listed:
            step["artifacts"] = listed[step["id"]]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    for name in FILES:
        (root / EVIDENCE / name).parent.mkdir(parents=True, exist_ok=True)
        (root / EVIDENCE / name).write_text(f"synthetic {name}\n", encoding="utf-8")


def evidence_of(root: Path, gate: str) -> list[str]:
    project = Project.load(root)
    return default_evidence(project, find_migration(project, "RET-001"), gate)


@pytest.mark.parametrize("gate", sorted(EXPECTED))
def test_each_gate_reviews_its_own_evidence(project: Path, gate: str) -> None:
    write_evidence(project)
    assert evidence_of(project, gate) == EXPECTED[gate]


def test_a_file_that_no_step_lists_is_not_g3_evidence(project: Path) -> None:
    write_evidence(project)
    found = {path for gate in EXPECTED for path in evidence_of(project, gate)}
    assert f"{EVIDENCE}/scratch.md" not in found


def test_g1_and_g2_review_no_verify_evidence(project: Path) -> None:
    write_evidence(project)
    for gate in ("G1", "G2"):
        assert not [p for p in evidence_of(project, gate) if p.startswith(f"{EVIDENCE}/")], gate


def test_g3_skips_a_listed_artifact_that_does_not_exist(project: Path) -> None:
    write_evidence(project, {**LISTED, "V14": ["evidence/report-parity.md"]})
    assert evidence_of(project, "G3") == EXPECTED["G3"]


def test_g3_reviews_nothing_before_verify_wrote_a_summary(project: Path) -> None:
    write_evidence(project)
    (project / SUMMARY).unlink()
    assert evidence_of(project, "G3") == []


def test_g3_reads_the_summary_it_is_given_and_asks_which_files_exist(project: Path) -> None:
    """At an older commit, the caller says which files existed then (as `judge` does)."""
    write_evidence(project)
    loaded = Project.load(project)
    manifest = find_migration(loaded, "RET-001")
    then = {SUMMARY, f"{EVIDENCE}/parity.md"}
    assert default_evidence(loaded, manifest, "G3", exists=then.__contains__) == [
        f"{EVIDENCE}/parity.md",
        SUMMARY,
    ]


def test_a_new_file_in_a_signed_folder_changes_that_gate_only(project: Path) -> None:
    write_evidence(project)
    before = {gate: evidence_of(project, gate) for gate in EXPECTED}
    (project / EVIDENCE / "uat" / "case_mar.md").write_text("synthetic\n", encoding="utf-8")
    after = {gate: evidence_of(project, gate) for gate in EXPECTED}
    assert after["G4"] == sorted([*before["G4"], f"{EVIDENCE}/uat/case_mar.md"])
    assert {gate: after[gate] for gate in ("G3", "G5", "G6")} == {
        gate: before[gate] for gate in ("G3", "G5", "G6")
    }


def test_g3_reads_the_summary_of_the_project_it_judges_not_the_working_tree(project: Path) -> None:
    """At an older commit, `judge` loads that commit's files; the list must come from them (Q-047).

    The project is loaded first and the file on disk changed afterwards: the loaded copy, which
    stands for the commit being judged, decides what G3 reviews.
    """
    write_evidence(project)
    loaded = Project.load(project)
    write_evidence(project, {"V9": ["evidence/scratch.md"]})
    found = default_evidence(loaded, find_migration(loaded, "RET-001"), "G3")
    assert found == EXPECTED["G3"]
