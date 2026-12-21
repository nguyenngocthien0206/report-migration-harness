"""Solved when: "An agent principal is rejected" (SPEC 26.1, 9; SGN-001).

An agent is known by `HARNESS_AGENT` or `CLAUDE_CODE_CHILD_SESSION`, or by a principal that starts
with `agent:`. It may request a sign-off; it never records, closes, applies a regression or passes
a gate. A refused command changes no file.
"""

from __future__ import annotations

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
    harness,
    make_key,
    manifest,
    record,
    record_file,
)

from git_repo import MANIFEST, isolate

AGENTS: dict[str, dict[str, str | None]] = {
    "HARNESS_AGENT": {"HARNESS_AGENT": "1"},
    "CLAUDE_CODE_CHILD_SESSION": {"CLAUDE_CODE_CHILD_SESSION": "1"},
}


@pytest.fixture(scope="module")
def key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_key(tmp_path_factory.mktemp("keys"), "signoff")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, key: Path) -> Path:
    """A requested G1 record with a conditional approval by the data owner, committed signed."""
    root = build_solo_base(examples, tmp_path_factory.mktemp("agents") / "base", key)
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    harness(
        root,
        "signoff",
        "record",
        "RET-001",
        "G1",
        "--role",
        "data_owner",
        "--decision",
        "approve_with_conditions",
        "--condition",
        "Finance confirms pending orders|2027-01-15",
        "--by",
        SOLO_EMAIL,
    )
    commit(root, key)
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


def unchanged(root: Path) -> tuple[bytes, bytes]:
    return (root / MANIFEST).read_bytes(), record_file(root, "G1").read_bytes()


def record_args(by: str = SOLO_EMAIL) -> tuple[str, ...]:
    return (
        "signoff",
        "record",
        "RET-001",
        "G1",
        "--role",
        "sme",
        "--decision",
        "approve",
        "--by",
        by,
    )


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_agent_cannot_record(repo: Path, variable: str) -> None:
    before = unchanged(repo)
    run = harness(repo, *record_args(), code=1, env=AGENTS[variable])
    assert "agent" in run.message.lower()
    assert unchanged(repo) == before


def test_agent_principal_cannot_record(repo: Path) -> None:
    before = unchanged(repo)
    harness(repo, *record_args("agent:claude"), code=1)
    assert unchanged(repo) == before
    assert not any(
        line["event"] == "signoff_recorded" and line["by"].startswith("agent:")
        for line in audit(repo)
    )


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_agent_cannot_close_a_condition(repo: Path, variable: str) -> None:
    before = unchanged(repo)
    args = ("signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    harness(repo, *args, code=1, env=AGENTS[variable])
    assert unchanged(repo) == before


def test_agent_principal_cannot_close_a_condition(repo: Path) -> None:
    before = unchanged(repo)
    harness(repo, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", "agent:x", code=1)
    assert unchanged(repo) == before
    assert record(repo, "G1")["approvals"][0]["conditions"][0]["closed_at"] is None


@pytest.fixture
def passed(repo: Path, key: Path) -> Path:
    """RET-001 in `analyzed` with a valid G1, and then its analysis changed."""
    harness(repo, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    harness(repo, *record_args())
    commit(repo, key)
    harness(repo, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    append(repo, ANALYSIS)
    return repo


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_agent_cannot_apply_a_regression(passed: Path, variable: str) -> None:
    before = unchanged(passed)
    args = ("signoff", "check", "--apply", "--by", SOLO_EMAIL)
    harness(passed, *args, code=1, env=AGENTS[variable])
    assert unchanged(passed) == before
    assert manifest(passed)["status"] == "analyzed"


def test_agent_principal_cannot_apply_a_regression(passed: Path) -> None:
    before = unchanged(passed)
    harness(passed, "signoff", "check", "--apply", "--by", "agent:x", code=1)
    assert unchanged(passed) == before


def test_agent_may_still_see_the_regression(passed: Path) -> None:
    run = harness(passed, "signoff", "check", code=1, env=AGENTS["HARNESS_AGENT"])
    assert run.data["regressions"][0]["applied"] is False


@pytest.fixture
def signed(repo: Path, key: Path) -> Path:
    """A valid G1 record: the condition is closed and the SME approved, committed signed."""
    harness(repo, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    harness(repo, *record_args())
    commit(repo, key)
    return repo


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_agent_cannot_enter_a_gated_state(signed: Path, variable: str) -> None:
    before = (signed / MANIFEST).read_bytes()
    args = ("state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    run = harness(signed, *args, code=1, env=AGENTS[variable])
    assert "agent" in run.message.lower()
    assert (signed / MANIFEST).read_bytes() == before


def test_agent_principal_cannot_enter_a_gated_state(signed: Path) -> None:
    run = harness(signed, "state", "set", "RET-001", "analyzed", "--by", "agent:claude", code=1)
    assert "agent" in run.message.lower()
    assert manifest(signed)["status"] == "extracted"


def test_the_same_record_opens_the_gate_for_a_human(signed: Path) -> None:
    """The control of the two tests above: only the caller differs."""
    harness(signed, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    assert manifest(signed)["status"] == "analyzed"


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_agent_may_request_a_signoff(repo: Path, variable: str) -> None:
    harness(repo, "signoff", "request", "RET-001", "G2", "--by", "claude", env=AGENTS[variable])
    assert record(repo, "G2")["approvals"] == []
    line = audit(repo)[-1]
    assert line["event"] == "signoff_requested"
    assert line["by"].startswith("agent:")
