"""SPEC 24 criterion 8 and the state commands, as a user, CI or an agent hook runs them."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from git_repo import (
    AGENT_VARIABLES,
    BUNDLE,
    INGEST,
    LEGACY,
    MANIFEST,
    MART_SQL,
    PIPELINE,
    STAGING_SQL,
    TARGET,
    Bases,
    GitRepo,
    isolate,
)
from harness.core.loading import parse_yaml

type Run = Callable[..., subprocess.CompletedProcess[str]]
type RepoAt = Callable[[str], GitRepo]

LABEL = "oracle-change-approved"
HUMAN = "retail-owner@example.com"
SIGNOFF_G2 = "migrations/RET-001-monthly-net-revenue/signoffs/G2.yaml"


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def repo_at(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RepoAt:
    """Also removes the variables that mark the caller as an agent: the tests act as a human."""
    isolate(monkeypatch)
    return lambda state: bases.copy(state, tmp_path / "repo")


@pytest.fixture
def repo(repo_at: RepoAt) -> GitRepo:
    return repo_at("approved")


def payload(result: subprocess.CompletedProcess[str], code: int = 0) -> dict[str, Any]:
    """Return the JSON document, which must be the only thing on stdout."""
    assert result.returncode == code, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    data = json.loads(result.stdout)
    assert isinstance(data, dict)
    return data


def history(repo: GitRepo) -> list[dict[str, Any]]:
    data = parse_yaml((repo.root / MANIFEST).read_text(encoding="utf-8")).data
    entries: list[dict[str, Any]] = data["history"]
    assert data["status"] == entries[-1]["to"]
    return entries


# --- harness guard --base -------------------------------------------------------------------------


def test_guard_blocks_oracle_changes_without_the_label(run_tool: Run, repo: GitRepo) -> None:
    """SPEC 24 criterion 8, first half."""
    repo.append(TARGET)
    repo.append(MART_SQL)
    repo.commit()
    data = payload(run_tool("harness", "guard", "--base", "main", "--json", cwd=repo.root), 1)
    assert set(data) == {"status", "base", "label", "changed", "findings"}
    assert (data["status"], data["label"], data["changed"]) == ("fail", False, 2)
    assert data["base"] in {"main", repo.git("rev-parse", "main").strip()}
    for finding in data["findings"]:
        assert set(finding) == {"rule", "severity", "message", "hint", "location"}
        assert finding["severity"] == "error"
    (finding,) = [f for f in data["findings"] if f["rule"].startswith("guard/")]
    assert finding["rule"] == "guard/oracle"
    assert finding["location"].partition(":")[0] == TARGET
    # The target contract is evidence of G2, which RET-001 passed: the record no longer counts.
    (signoff,) = [f for f in data["findings"] if not f["rule"].startswith("guard/")]
    assert (signoff["rule"], signoff["location"]) == ("SGN-001", SIGNOFF_G2)


def test_guard_passes_with_the_label(run_tool: Run, repo: GitRepo) -> None:
    """The legacy contract is protected, but no sign-off of the example names it as evidence."""
    repo.append(LEGACY)
    command = ("harness", "guard", "--base", "main", "--json")
    labels = ("--label", "documentation", "--label", LABEL)
    data = payload(run_tool(*command, *labels, cwd=repo.root))
    assert (data["status"], data["label"], data["changed"]) == ("pass", True, 1)
    assert [(f["rule"], f["severity"]) for f in data["findings"]] == [("guard/oracle", "warning")]
    other = payload(run_tool(*command, "--label", "documentation", cwd=repo.root), 1)
    assert other["label"] is False


def test_label_never_downgrades_a_signoff_finding(run_tool: Run, repo: GitRepo) -> None:
    repo.append(TARGET)
    command = ("harness", "guard", "--base", "main", "--json", "--label", LABEL)
    data = payload(run_tool(*command, cwd=repo.root), 1)
    assert (data["status"], data["label"]) == ("fail", True)
    found = {(f["rule"], f["severity"]) for f in data["findings"]}
    assert found == {("guard/oracle", "warning"), ("SGN-001", "error")}


def test_guard_passes_without_oracle_changes(run_tool: Run, repo: GitRepo, tmp_path: Path) -> None:
    repo.append(MART_SQL)
    command = ("guard", "--base", "main", "--root", str(repo.root), "--json")
    data = payload(run_tool("harness", *command, cwd=tmp_path))
    assert (data["status"], data["changed"], data["findings"]) == ("pass", 1, [])


def test_guard_text_names_the_file_and_the_label(run_tool: Run, repo: GitRepo) -> None:
    repo.append(TARGET)
    result = run_tool("harness", "guard", "--base", "main", cwd=repo.root)
    assert result.returncode == 1
    assert TARGET in result.stdout
    assert LABEL in result.stdout + result.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        ["--base", "no-such-branch"],
        [],
        ["--hook"],
        ["--path", MART_SQL],
        ["--base", "main", "--hook", "--path", MART_SQL],
    ],
)
def test_guard_wrong_usage(run_tool: Run, repo: GitRepo, arguments: list[str]) -> None:
    result = run_tool("harness", "guard", *arguments, cwd=repo.root)
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    # A wrong call must never look like an answer to a hook.
    assert "guard-hook" not in result.stdout + result.stderr


# --- harness guard --hook -------------------------------------------------------------------------


def test_hook_protocol_block(run_tool: Run, repo: GitRepo) -> None:
    """SPEC 24 criterion 8, second half, and SPEC 16.4."""
    result = run_tool("harness", "guard", "--hook", "--path", TARGET, cwd=repo.root)
    assert result.returncode == 2
    assert "guard-hook-block" in result.stderr
    assert result.stderr.replace("guard-hook-block", "").strip(" :\n"), "the reason is missing"
    assert "guard-hook-ok" not in result.stdout + result.stderr


def test_hook_protocol_allow(run_tool: Run, repo: GitRepo) -> None:
    result = run_tool("harness", "guard", "--hook", "--path", MART_SQL, cwd=repo.root)
    assert result.returncode == 0
    assert "guard-hook-ok" in result.stdout
    assert "guard-hook-block" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("variable", "file", "allowed"),
    [("build", None, True), (None, "build", True), ("runtime", "build", False)],
)
def test_hook_uses_the_mode(
    run_tool: Run, repo: GitRepo, variable: str | None, file: str | None, allowed: bool
) -> None:
    if file:
        repo.write(".claude/settings.local.json", json.dumps({"env": {"HARNESS_MODE": file}}))
    env = {"HARNESS_MODE": variable} if variable else {}
    arguments = ("--hook", "--path", TARGET, "--root", str(repo.root))
    assert run_tool("harness", "guard", *arguments, env=env).returncode == (0 if allowed else 2)


# --- harness state show ---------------------------------------------------------------------------


def show(run_tool: Run, repo: GitRepo) -> dict[str, Any]:
    data = payload(run_tool("harness", "state", "show", "RET-001", "--json", cwd=repo.root))
    assert set(data) == {"id", "status", "oracle_hash", "next", "protected"}
    assert data["id"] == "RET-001"
    assert data["protected"] == sorted(set(data["protected"]))
    return data


def test_show_an_approved_migration(run_tool: Run, repo: GitRepo) -> None:
    data = show(run_tool, repo)
    assert data["status"] == "approved"
    hashes = data["oracle_hash"]
    assert set(hashes) == {"recorded", "current", "matches"}
    assert hashes["matches"] is True
    assert hashes["recorded"] == hashes["current"] == history(repo)[4]["oracle_hash"]
    assert set(data["next"]) == {"state", "gate", "blockers"}
    assert data["next"]["state"] == "shadow"
    assert data["next"]["gate"] is None
    assert data["next"]["blockers"]
    assert {BUNDLE, LEGACY, INGEST, STAGING_SQL, TARGET} <= set(data["protected"])
    assert not {MART_SQL, PIPELINE} & set(data["protected"])


def test_show_a_changed_oracle(run_tool: Run, repo: GitRepo) -> None:
    repo.append(TARGET)
    hashes = show(run_tool, repo)["oracle_hash"]
    assert hashes["matches"] is False
    assert hashes["recorded"] != hashes["current"]


def test_show_an_early_migration(run_tool: Run, repo_at: RepoAt) -> None:
    data = show(run_tool, repo_at("extracted"))
    assert data["oracle_hash"] is None
    assert (data["next"]["state"], data["next"]["gate"]) == ("analyzed", "G1")
    assert data["next"]["blockers"], "nothing can verify a sign-off yet"
    assert BUNDLE in data["protected"]
    assert not {LEGACY, TARGET, INGEST} & set(data["protected"])


def test_show_without_a_next_state(run_tool: Run, repo_at: RepoAt) -> None:
    assert show(run_tool, repo_at("retired"))["next"] is None


def test_show_as_text_and_unknown_migration(run_tool: Run, repo: GitRepo) -> None:
    result = run_tool("harness", "state", "show", "RET-001", cwd=repo.root)
    assert result.returncode == 0
    assert "approved" in result.stdout
    unknown = run_tool("harness", "state", "show", "RET-999", cwd=repo.root)
    assert unknown.returncode == 2
    assert "RET-999" in unknown.stderr


# --- harness state set ----------------------------------------------------------------------------


def set_state(run_tool: Run, repo: GitRepo, *arguments: str, **env: str) -> Any:
    return run_tool("harness", "state", "set", "RET-001", *arguments, cwd=repo.root, env=env)


def test_set_moves_forward(run_tool: Run, repo_at: RepoAt) -> None:
    repo = repo_at("inventoried")
    payload(set_state(run_tool, repo, "extracted", "--by", HUMAN, "--json"))
    last = history(repo)[-1]
    assert (last["from"], last["to"], last["by"]) == ("inventoried", "extracted", HUMAN)
    # The clock of the command, in UTC.
    assert last["at"].endswith("Z")
    assert len(last["at"]) == len("2026-12-24T02:30:15Z")


def test_set_without_by_records_the_git_user_or_nothing(run_tool: Run, repo: GitRepo) -> None:
    """The history never gets an entry of an unknown person."""
    before = (repo.root / MANIFEST).read_bytes()
    result = set_state(run_tool, repo, "blocked", "--note", "waiting for access")
    assert result.returncode == 2
    assert "--by" in result.stderr
    assert (repo.root / MANIFEST).read_bytes() == before
    repo.git("config", "user.email", HUMAN)
    result = set_state(run_tool, repo, "blocked", "--note", "waiting for access")
    assert result.returncode == 0, result.stderr
    assert history(repo)[-1]["by"] == HUMAN
    assert history(repo)[-1]["note"] == "waiting for access"


def test_set_moves_back_for_a_human(run_tool: Run, repo: GitRepo) -> None:
    result = set_state(run_tool, repo, "implemented", "--by", HUMAN, "--note", "wrong rounding")
    assert result.returncode == 0, result.stderr
    assert history(repo)[-1]["to"] == "implemented"


@pytest.mark.parametrize(
    ("start", "arguments", "code"),
    [
        ("extracted", ["analyzed", "--by", HUMAN], 1),
        ("approved", ["implemented", "--by", HUMAN], 1),
        ("approved", ["implemented", "--by", "agent:claude", "--note", "try again"], 1),
        ("approved", ["finished", "--by", HUMAN], 2),
    ],
    ids=["gate", "no note", "agent moves back", "unknown state"],
)
def test_set_refuses(
    run_tool: Run, repo_at: RepoAt, start: str, arguments: list[str], code: int
) -> None:
    repo = repo_at(start)
    before = (repo.root / MANIFEST).read_bytes()
    result = set_state(run_tool, repo, *arguments, "--json")
    payload(result, code)
    assert result.stderr.strip()
    assert (repo.root / MANIFEST).read_bytes() == before


@pytest.mark.parametrize("variable", AGENT_VARIABLES)
def test_agent_cannot_claim_to_be_a_human(run_tool: Run, repo: GitRepo, variable: str) -> None:
    """The environment of the command gives the agent away, whatever `--by` says."""
    before = (repo.root / MANIFEST).read_bytes()
    back = ("implemented", "--by", HUMAN, "--note", "try again")
    result = set_state(run_tool, repo, *back, **{variable: "1"})
    assert result.returncode == 1
    assert "human" in result.stderr.lower()
    assert (repo.root / MANIFEST).read_bytes() == before


@pytest.mark.parametrize("variable", AGENT_VARIABLES)
def test_agent_is_refused_at_a_gate(run_tool: Run, repo_at: RepoAt, variable: str) -> None:
    repo = repo_at("extracted")
    before = (repo.root / MANIFEST).read_bytes()
    result = set_state(run_tool, repo, "analyzed", "--by", HUMAN, **{variable: "1"})
    assert result.returncode == 1
    assert "agent" in result.stderr.lower()
    assert (repo.root / MANIFEST).read_bytes() == before
