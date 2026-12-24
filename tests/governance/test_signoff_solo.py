"""Profile `solo` end to end: a gate opens only with a record committed with the sign-off key.

Solved when: "A gated transition is refused without a valid record" and "`solo`: signed-commit
approval works on the demo" (SPEC 9, 26.1, 27.2, D-041). Each test works on a Git copy of the
example project with throwaway SSH keys made here; the user's keys and agent are never used.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    ALLOWED_SIGNERS,
    SOLO_EMAIL,
    audit,
    build_solo_base,
    commit,
    copy_repo,
    gate_evidence,
    git,
    harness,
    make_key,
    manifest,
    record,
    record_file,
    rewrite_record,
    signer_line,
    statuses,
)

from git_repo import FOLDER, MANIFEST, isolate

LEGACY = "catalog/contracts/legacy/legacy.retail.ret_001_vw_export_monthly_revenue.odcs.yaml"
G1_EVIDENCE = [
    LEGACY,
    f"{FOLDER}/analysis.md",
    f"{FOLDER}/legacy/bundle.yaml",
    f"{FOLDER}/legacy/vw_ExportMonthlyRevenue.sql",
    f"{FOLDER}/legacy/workbooks/doanh_thu_theo_thang.workbook.yaml",
]
EXTRA = ("--evidence", "waves/wave-1.yaml")
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class Keys:
    """The sign-off key that `allowed_signers` trusts, and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    return build_solo_base(examples, tmp_path_factory.mktemp("solo") / "base", keys.signoff)


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


def request(root: Path, gate: str = "G1") -> None:
    harness(root, "signoff", "request", "RET-001", gate, "--by", SOLO_EMAIL)


def decide(root: Path, gate: str, role: str, decision: str = "approve", *more: str) -> Any:
    args = ("--role", role, "--decision", decision, "--by", SOLO_EMAIL, *more)
    return harness(root, "signoff", "record", "RET-001", gate, *args).data


def approve_g1(root: Path, sme: str = "approve") -> None:
    request(root)
    decide(root, "G1", "data_owner")
    decide(root, "G1", "sme", sme)


def move(root: Path, to: str, code: int = 0, *more: str) -> str:
    """Run `harness state set` and return its message (the error when refused)."""
    before = (root / MANIFEST).read_bytes()
    run = harness(root, "state", "set", "RET-001", to, "--by", SOLO_EMAIL, *more, code=code)
    if code:
        assert (root / MANIFEST).read_bytes() == before
    return run.message


# --- refused without a valid record ---------------------------------------------------------------


def test_gate_is_refused_without_a_record(repo: Path) -> None:
    message = move(repo, "analyzed", 1)
    assert "G1" in message
    assert "signoff request" in message


def test_gate_is_refused_while_a_required_role_is_missing(repo: Path, keys: Keys) -> None:
    request(repo)
    decide(repo, "G1", "data_owner")
    commit(repo, keys.signoff)
    assert record(repo, "G1")["status"] == "pending"
    assert "sme" in move(repo, "analyzed", 1)


def test_gate_is_refused_after_a_reject(repo: Path, keys: Keys) -> None:
    approve_g1(repo, sme="reject")
    commit(repo, keys.signoff)
    assert record(repo, "G1")["status"] == "rejected"
    assert "G1" in move(repo, "analyzed", 1)


def test_gate_is_refused_while_the_record_is_not_committed(repo: Path) -> None:
    approve_g1(repo)
    assert record(repo, "G1")["status"] == "approved"
    assert "commit" in move(repo, "analyzed", 1).lower()


def test_gate_is_refused_when_the_record_changed_after_its_commit(repo: Path, keys: Keys) -> None:
    approve_g1(repo)
    commit(repo, keys.signoff)
    rewrite_record(repo, "G1", lambda data: data["approvals"][1].update(comment="Edited later."))
    assert "commit" in move(repo, "analyzed", 1).lower()


def test_gate_is_refused_when_signed_with_another_key(repo: Path, keys: Keys) -> None:
    """Git shows `U` for an SSH key that is not in the allowed signers file."""
    approve_g1(repo)
    commit(repo, keys.other)
    assert "`U`" in move(repo, "analyzed", 1)


def test_gate_is_refused_when_the_commit_is_unsigned(repo: Path) -> None:
    approve_g1(repo)
    commit(repo, None)
    assert "`N`" in move(repo, "analyzed", 1)


def test_gate_is_refused_when_the_signer_is_not_the_principal(repo: Path, keys: Keys) -> None:
    """A trusted key of somebody else is no sign-off of the one principal."""
    path = repo / ALLOWED_SIGNERS
    path.write_text(
        path.read_text(encoding="utf-8") + signer_line("other.person@example.com", keys.other),
        encoding="utf-8",
    )
    approve_g1(repo)
    commit(repo, keys.other)
    message = move(repo, "analyzed", 1)
    assert "other.person@example.com" in message


def test_gate_is_refused_for_an_agent_in_a_hand_written_record(repo: Path, keys: Keys) -> None:
    """SGN-001: even a correctly signed record does not count with an agent as approver."""
    approve_g1(repo)
    rewrite_record(repo, "G1", lambda data: data["approvals"][1].update(principal="agent:claude"))
    commit(repo, keys.signoff)
    message = move(repo, "analyzed", 1)
    assert "agent:claude" in message
    assert "SGN-001" in message
    row = statuses(repo)["G1"]
    assert row["valid"] is False
    assert any("SGN-001" in problem for problem in row["problems"])


@pytest.mark.parametrize("left_out", G1_EVIDENCE)
def test_gate_is_refused_when_an_approval_leaves_out_evidence(
    repo: Path, keys: Keys, left_out: str
) -> None:
    """A signed record counts only if every approval lists all of the gate's evidence."""
    approve_g1(repo)
    rewrite_record(
        repo,
        "G1",
        lambda data: data["approvals"][0].update(
            evidence=[e for e in data["approvals"][0]["evidence"] if e["path"] != left_out]
        ),
    )
    commit(repo, keys.signoff)
    message = move(repo, "analyzed", 1)
    assert left_out in message
    (problem,) = [p for p in statuses(repo)["G1"]["problems"] if "evidence the gate needs" in p]
    assert problem == (
        f"`{SOLO_EMAIL}` (data_owner) did not approve evidence the gate needs: {left_out}."
    )


def test_extra_evidence_keeps_the_record_valid(repo: Path, keys: Keys) -> None:
    """The control: evidence beyond the gate's own (`request` and `record --evidence`) is fine."""
    harness(repo, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL, *EXTRA)
    decide(repo, "G1", "data_owner", "approve", *EXTRA)
    decide(repo, "G1", "sme")
    for item in record(repo, "G1")["approvals"]:
        assert [e["path"] for e in item["evidence"]] == sorted([*G1_EVIDENCE, EXTRA[1]])
    commit(repo, keys.signoff)
    assert statuses(repo)["G1"]["valid"] is True
    move(repo, "analyzed")


def test_gate_is_refused_without_the_allowed_signers_file(repo: Path, keys: Keys) -> None:
    approve_g1(repo)
    commit(repo, keys.signoff)
    (repo / ALLOWED_SIGNERS).unlink()
    assert "allowed_signers" in move(repo, "analyzed", 1)


def test_users_git_signing_setup_plays_no_part(repo: Path, keys: Keys, tmp_path: Path) -> None:
    """A global allowed signers file that trusts the other key must not make it count."""
    trusted = tmp_path / "global_allowed_signers"
    trusted.write_text(signer_line(SOLO_EMAIL, keys.other), encoding="utf-8")
    config = tmp_path / "gitconfig"
    config.write_text(f'[gpg "ssh"]\n\tallowedSignersFile = {trusted}\n', encoding="utf-8")
    approve_g1(repo)
    commit(repo, keys.other)
    run = harness(
        repo,
        "state",
        "set",
        "RET-001",
        "analyzed",
        "--by",
        SOLO_EMAIL,
        code=1,
        env={"GIT_CONFIG_GLOBAL": str(config)},
    )
    assert "`U`" in run.message


# --- the gate opens -------------------------------------------------------------------------------


def test_signed_record_opens_the_gate(repo: Path, keys: Keys) -> None:
    approve_g1(repo)
    commit(repo, keys.signoff)
    run = harness(repo, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    assert run.data == {"id": "RET-001", "from": "extracted", "to": "analyzed", "by": SOLO_EMAIL}
    data = manifest(repo)
    entry = data["history"][-1]
    assert data["status"] == "analyzed"
    assert (entry["from"], entry["to"], entry["by"]) == ("extracted", "analyzed", SOLO_EMAIL)
    assert entry["signoff"] == "signoffs/G1.yaml"
    assert str(entry["oracle_hash"]).startswith("sha256:")


def test_gate_passage_writes_a_state_changed_audit_line(repo: Path, keys: Keys) -> None:
    approve_g1(repo)
    commit(repo, keys.signoff)
    move(repo, "analyzed")
    line = audit(repo)[-1]
    assert line["event"] == "state_changed"
    assert STAMP.match(line["at"])
    expected = {
        "by": SOLO_EMAIL,
        "migration": "RET-001",
        "from": "extracted",
        "to": "analyzed",
        "gate": "G1",
        "signoff": "signoffs/G1.yaml",
    }
    assert {key: line.get(key) for key in expected} == expected


def test_record_is_bound_to_the_evidence_hashes(repo: Path) -> None:
    approve_g1(repo)
    data = record(repo, "G1")
    assert data["governance_profile"] == "solo"
    assert data["review_bundle"] == "build/signoff/RET-001/G1/"
    assert [item["role"] for item in data["approvals"]] == ["data_owner", "sme"]
    for item in data["approvals"]:
        assert item["principal"] == SOLO_EMAIL
        assert "forge_approval" not in item
        paths = [evidence["path"] for evidence in item["evidence"]]
        assert paths == sorted(G1_EVIDENCE)
        for evidence in item["evidence"]:
            content = (repo / evidence["path"]).read_bytes().replace(b"\r\n", b"\n")
            assert evidence["sha256"] == hashlib.sha256(content).hexdigest()


def test_status_reports_a_valid_record(repo: Path, keys: Keys) -> None:
    approve_g1(repo)
    commit(repo, keys.signoff)
    run = harness(repo, "signoff", "status", "RET-001")
    (row,) = run.data["migrations"]
    assert (row["id"], row["state"]) == ("RET-001", "extracted")
    (item,) = row["signoffs"]
    assert item == {
        "gate": "G1",
        "path": f"{FOLDER}/signoffs/G1.yaml",
        "status": "approved",
        "valid": True,
        "problems": [],
        "changed": [],
    }


def test_a_merge_commit_keeps_the_signed_record(repo: Path, keys: Keys) -> None:
    """Q-045: merged with a merge commit, the commit that last changed the record stays signed."""
    git(repo, "checkout", "-q", "-b", "signoff-g1")
    approve_g1(repo)
    commit(repo, keys.signoff)
    git(repo, "checkout", "-q", "work")
    commit(repo, None, "other work")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "signoff-g1")
    move(repo, "analyzed")


# --- conditions and later gates -------------------------------------------------------------------


@pytest.fixture(scope="module")
def ready_base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    folder = tmp_path_factory.mktemp("ready") / "base"
    return build_solo_base(examples, folder, keys.signoff, state="ingestion_ready")


@pytest.fixture
def ready(ready_base: Path, tmp_path: Path) -> Path:
    return copy_repo(ready_base, tmp_path / "ready")


def test_open_condition_of_g1_blocks_g2_until_closed(ready: Path, keys: Keys) -> None:
    """SPEC 27.2 step 5: conditions must be closed before the next gate."""
    request(ready, "G1")
    data = decide(
        ready,
        "G1",
        "data_owner",
        "approve_with_conditions",
        "--condition",
        "Finance confirms pending orders|2027-01-15",
    )
    assert data["status"] == "pending"
    data = decide(ready, "G1", "sme")
    assert data["status"] == "approved_with_open_conditions"
    (owner,) = [item for item in record(ready, "G1")["approvals"] if item["role"] == "data_owner"]
    assert owner["conditions"] == [
        {
            "id": "G1-C1",
            "text": "Finance confirms pending orders",
            "due": "2027-01-15",
            "closed_at": None,
        }
    ]
    request(ready, "G2")
    decide(ready, "G2", "data_owner")
    decide(ready, "G2", "platform_owner")
    commit(ready, keys.signoff)
    message = move(ready, "specified", 1)
    assert "G1-C1" in message
    run = harness(ready, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    assert run.data == {"id": "RET-001", "gate": "G1", "condition": "G1-C1", "closed": True}
    closed = record(ready, "G1")
    assert closed["status"] == "approved"
    assert STAMP.match(str(closed["approvals"][0]["conditions"][0]["closed_at"]))
    line = audit(ready)[-1]
    assert (line["event"], line["condition"], line["by"]) == (
        "condition_closed",
        "G1-C1",
        SOLO_EMAIL,
    )
    commit(ready, keys.signoff)
    move(ready, "specified")
    assert manifest(ready)["history"][-1]["signoff"] == "signoffs/G2.yaml"


def test_a_condition_is_closed_once(ready: Path) -> None:
    request(ready, "G1")
    decide(
        ready,
        "G1",
        "data_owner",
        "approve_with_conditions",
        "--condition",
        "Check totals|2027-01-15",
    )
    harness(ready, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    harness(ready, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL, code=1)
    harness(ready, "signoff", "close", "RET-001", "G1", "G1-C9", "--by", SOLO_EMAIL, code=1)


def test_ingestion_ready_needs_no_record_of_its_own(repo: Path, keys: Keys) -> None:
    """Q-048: only the missing verify evidence (V4, L0, L1) blocks it, never a missing G2 record."""
    approve_g1(repo)
    commit(repo, keys.signoff)
    move(repo, "analyzed")
    message = move(repo, "ingestion_ready", 1)
    assert "harness verify" in message
    assert "is solved" not in message, "nothing waits for another problem any more"
    assert "G2" not in message


def test_g6_lite_needs_only_the_data_owner(repo: Path, keys: Keys) -> None:
    """SPEC 9: `retire_without_migration` needs G6-lite by the data owner."""
    gate_evidence(repo, "G6")
    request(repo, "G6")
    decide(repo, "G6", "data_owner")
    commit(repo, keys.signoff)
    move(repo, "retire_without_migration", 0, "--note", "Nobody reads the report.")
    data = manifest(repo)
    assert data["status"] == "retire_without_migration"
    assert data["history"][-1]["signoff"] == "signoffs/G6.yaml"
    assert statuses(repo)["G6"]["valid"] is True


def test_g6_lite_is_refused_without_the_data_owner(repo: Path, keys: Keys) -> None:
    gate_evidence(repo, "G6")
    request(repo, "G6")
    decide(repo, "G6", "platform_owner")
    commit(repo, keys.signoff)
    message = move(repo, "retire_without_migration", 1, "--note", "Nobody reads the report.")
    assert "data_owner" in message


def test_full_retirement_gate_still_needs_every_role(repo: Path) -> None:
    """G6-lite is only for `retire_without_migration`; the record says what the full G6 needs."""
    gate_evidence(repo, "G6")
    request(repo, "G6")
    assert decide(repo, "G6", "data_owner")["status"] == "pending"


def test_record_path_is_the_gate_file(repo: Path) -> None:
    request(repo, "G3")
    assert record_file(repo, "G3").is_file()
    assert record(repo, "G3")["gate"] == "G3"
