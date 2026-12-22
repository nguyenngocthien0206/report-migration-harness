"""Solved when: "A changed evidence hash invalidates a sign-off and regresses the state".

SPEC 27.2 step 4: the record is invalidated, the migration returns to the state before the gate,
and the owners are told. `harness signoff check --apply` writes the step back; the guard fails
(SGN-001) while it is missing and accepts only the step back that the rule allows.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from signoff_support import (
    ANALYSIS,
    SOLO_EMAIL,
    append,
    audit,
    build_solo_base,
    commit,
    copy_repo,
    git,
    harness,
    make_key,
    make_solo,
    manifest,
    record,
    statuses,
)

from git_repo import FOLDER, MANIFEST, isolate, put_at_state

RECORD = f"{FOLDER}/signoffs/G1.yaml"
TARGET = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
NOTE = f"G1 evidence changed: {ANALYSIS}"


@pytest.fixture(scope="module")
def key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_key(tmp_path_factory.mktemp("keys"), "signoff")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, key: Path) -> Path:
    """`main` has RET-001 in `analyzed`, passed with a valid G1 record signed by the principal."""
    root = build_solo_base(examples, tmp_path_factory.mktemp("passed") / "base", key)
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    for role in ("data_owner", "sme"):
        harness(
            root,
            "signoff",
            "record",
            "RET-001",
            "G1",
            "--role",
            role,
            "--decision",
            "approve",
            "--by",
            SOLO_EMAIL,
        )
    commit(root, key, "signoff: RET-001 G1")
    harness(root, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    commit(root, None, "RET-001 analyzed")
    git(root, "branch", "-f", "main", "HEAD")
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


def guard(root: Path, code: int, *labels: str) -> list[dict[str, str]]:
    options = [part for label in labels for part in ("--label", label)]
    findings: list[dict[str, str]] = harness(
        root, "guard", "--base", "main", *options, code=code
    ).data["findings"]
    return findings


def rules(findings: list[dict[str, str]]) -> set[str]:
    return {finding["rule"] for finding in findings if finding["severity"] == "error"}


def step_back(root: Path, to: str, by: str, note: str) -> None:
    """Write a step back into the manifest by hand, as a person with an editor could."""
    path = root / MANIFEST
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    status = next(i for i, line in enumerate(lines) if line.startswith("status: "))
    last = max(i for i, line in enumerate(lines) if line.startswith("  - {from: "))
    before = lines[status].split()[1]
    lines[status] = f"status: {to}\n"
    entry = (
        f'  - {{from: {before}, to: {to}, at: "2026-12-25T01:00:00Z", by: {by}, note: "{note}"}}\n'
    )
    lines.insert(last + 1, entry)
    path.write_text("".join(lines), encoding="utf-8")


def test_the_base_is_clean(repo: Path) -> None:
    assert statuses(repo)["G1"]["valid"] is True
    assert rules(guard(repo, 0)) == set()
    assert harness(repo, "signoff", "check").data == {"regressions": []}


def test_status_says_invalidated_and_names_the_file(repo: Path) -> None:
    append(repo, ANALYSIS)
    row = statuses(repo)["G1"]
    assert row["status"] == "invalidated"
    assert row["valid"] is False
    assert row["changed"] == [ANALYSIS]
    assert any(ANALYSIS in problem for problem in row["problems"])


def test_guard_fails_with_sgn001(repo: Path) -> None:
    append(repo, ANALYSIS)
    findings = guard(repo, 1)
    found = [finding for finding in findings if finding["rule"] == "SGN-001"]
    assert found
    assert found[0]["location"] == RECORD
    assert ANALYSIS in found[0]["message"]
    assert "signoff check --apply" in found[0]["hint"]


def test_guard_fails_with_sgn001_after_the_change_is_committed(repo: Path) -> None:
    append(repo, ANALYSIS)
    commit(repo, None, "edit the analysis")
    assert "SGN-001" in rules(guard(repo, 1))


def test_the_label_never_downgrades_a_signoff_finding(repo: Path) -> None:
    append(repo, ANALYSIS)
    findings = guard(repo, 1, "oracle-change-approved")
    assert "SGN-001" in rules(findings)


def test_check_exits_1_and_changes_nothing(repo: Path) -> None:
    append(repo, ANALYSIS)
    before = (repo / MANIFEST).read_bytes(), (repo / RECORD).read_bytes()
    run = harness(repo, "signoff", "check", code=1)
    assert run.data == {
        "regressions": [
            {
                "id": "RET-001",
                "gate": "G1",
                "from": "analyzed",
                "to": "extracted",
                "changed": [ANALYSIS],
                "applied": False,
            }
        ]
    }
    assert ((repo / MANIFEST).read_bytes(), (repo / RECORD).read_bytes()) == before


def test_check_apply_moves_back_writes_audit_and_the_guard_passes(repo: Path) -> None:
    append(repo, ANALYSIS)
    run = harness(repo, "signoff", "check", "--apply", "--by", SOLO_EMAIL)
    (row,) = run.data["regressions"]
    assert (row["gate"], row["from"], row["to"], row["applied"]) == (
        "G1",
        "analyzed",
        "extracted",
        True,
    )
    data = manifest(repo)
    assert data["status"] == "extracted"
    entry = data["history"][-1]
    assert {key: entry[key] for key in ("from", "to", "by", "note")} == {
        "from": "analyzed",
        "to": "extracted",
        "by": "harness",
        "note": NOTE,
    }
    assert record(repo, "G1")["status"] == "invalidated"
    events = {line["event"]: line for line in audit(repo)}
    invalidated = events["signoff_invalidated"]
    assert (invalidated["migration"], invalidated["gate"]) == ("RET-001", "G1")
    assert invalidated["changed"] == [ANALYSIS]
    regressed = events["state_regressed"]
    assert (regressed["migration"], regressed["from"], regressed["to"]) == (
        "RET-001",
        "analyzed",
        "extracted",
    )
    assert regressed["by"] == "harness"
    assert rules(guard(repo, 0)) == set()
    assert harness(repo, "signoff", "check").data == {"regressions": []}


def test_check_apply_names_the_owners_to_tell(repo: Path) -> None:
    append(repo, ANALYSIS)
    run = harness(repo, "signoff", "check", "--apply", "--by", SOLO_EMAIL, as_json=False)
    assert "analyzed -> extracted" in run.stdout
    assert ANALYSIS in run.stdout


def sign_again(repo: Path, key: Path) -> None:
    """Change the evidence, move back, and sign the gate again on the same branch."""
    append(repo, ANALYSIS)
    harness(repo, "signoff", "check", "--apply", "--by", SOLO_EMAIL)
    harness(repo, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    assert record(repo, "G1")["approvals"] == []
    for role in ("data_owner", "sme"):
        harness(
            repo,
            "signoff",
            "record",
            "RET-001",
            "G1",
            "--role",
            role,
            "--decision",
            "approve",
            "--by",
            SOLO_EMAIL,
        )
    commit(repo, key)


def test_a_new_request_after_invalidation_opens_the_gate_again(repo: Path, key: Path) -> None:
    sign_again(repo, key)
    harness(repo, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    assert manifest(repo)["status"] == "analyzed"


def test_guard_passes_after_the_gate_is_signed_again_on_the_same_branch(
    repo: Path, key: Path
) -> None:
    """The step back of `--apply` stays a valid step back once the evidence is approved again."""
    sign_again(repo, key)
    assert rules(guard(repo, 0)) == set()
    harness(repo, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    assert rules(guard(repo, 0)) == set()


@pytest.mark.parametrize(
    ("to", "by", "note", "changed"),
    [
        ("extracted", "harness", "rework of the analysis", True),
        ("extracted", SOLO_EMAIL, NOTE, True),
        ("inventoried", "harness", NOTE, True),
        ("extracted", "harness", NOTE, False),
        ("extracted", "harness", f"G2 evidence changed: {ANALYSIS}", True),
    ],
    ids=["other-note", "by-a-person", "wrong-target", "evidence-unchanged", "wrong-gate"],
)
def test_a_hand_written_step_back_still_gives_guard_history(
    repo: Path, to: str, by: str, note: str, changed: bool
) -> None:
    if changed:
        append(repo, ANALYSIS)
    step_back(repo, to, by, note)
    assert "guard/history" in rules(guard(repo, 1))


def test_the_rule_shaped_step_back_written_by_hand_passes(repo: Path) -> None:
    """The guard judges the entry, not who typed it: the same entry as `--apply` is allowed."""
    append(repo, ANALYSIS)
    step_back(repo, "extracted", "harness", NOTE)
    assert "guard/history" not in rules(guard(repo, 0))


# --- several gates: the earliest target wins ------------------------------------------------------


@pytest.fixture
def specified(tmp_path: Path, examples: Path, key: Path) -> Path:
    """RET-001 in `specified` with G1 and G2 records (no Git: `check` reads hashes only)."""
    root = Path(shutil.copytree(examples, tmp_path / "specified"))
    make_solo(root, key)
    put_at_state(root, "specified")
    for gate, roles in (("G1", ("data_owner", "sme")), ("G2", ("data_owner", "platform_owner"))):
        harness(root, "signoff", "request", "RET-001", gate, "--by", SOLO_EMAIL)
        for role in roles:
            harness(
                root,
                "signoff",
                "record",
                "RET-001",
                gate,
                "--role",
                role,
                "--decision",
                "approve",
                "--by",
                SOLO_EMAIL,
            )
    return root


def test_only_g2_changed_goes_back_to_ingestion_ready(specified: Path) -> None:
    append(specified, TARGET, "# synthetic edit\n")
    (row,) = harness(specified, "signoff", "check", code=1).data["regressions"]
    assert (row["gate"], row["from"], row["to"]) == ("G2", "specified", "ingestion_ready")
    assert row["changed"] == [TARGET]


def test_several_invalid_gates_the_earliest_target_wins(specified: Path) -> None:
    append(specified, TARGET, "# synthetic edit\n")
    append(specified, ANALYSIS)
    (row,) = harness(specified, "signoff", "check", code=1).data["regressions"]
    assert (row["gate"], row["from"], row["to"]) == ("G1", "specified", "extracted")
    before = len(manifest(specified)["history"])
    harness(specified, "signoff", "check", "--apply", "--by", SOLO_EMAIL)
    data = manifest(specified)
    assert data["status"] == "extracted"
    assert len(data["history"]) == before + 1


def test_evidence_of_a_gate_not_reached_is_no_regression(specified: Path) -> None:
    put_at_state(specified, "analyzed")
    append(specified, TARGET, "# synthetic edit\n")
    assert harness(specified, "signoff", "check").data == {"regressions": []}
    assert statuses(specified)["G2"]["status"] == "invalidated"


def test_a_removed_evidence_file_invalidates(specified: Path) -> None:
    (specified / f"{FOLDER}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml").unlink()
    (row,) = harness(specified, "signoff", "check", code=1).data["regressions"]
    assert row["gate"] == "G1"


def test_request_is_refused_until_the_step_back_is_written(repo: Path) -> None:
    """A passed gate with changed evidence moves back first (`check --apply`), then asks again."""
    append(repo, ANALYSIS)
    before = (repo / RECORD).read_bytes()
    harness(repo, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL, code=1)
    assert (repo / RECORD).read_bytes() == before
    harness(repo, "signoff", "check", "--apply", "--by", SOLO_EMAIL)
    harness(repo, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    assert record(repo, "G1")["approvals"] == []
