"""The whole way of an agent on the real RET-001: a prepared copy, a wrong mart, hints, green.

A fake agent writes first a mart that rounds every order, then the reference mart. It gets both as
files outside the copy, for the copy may hold no answer. The proof with a real agent is made by
hand; this one shows that the harness around it works.

L4 counts a control figure only when a commit signed with the owner's key holds the G2 record
(D-041). The copy has one commit, so that one is signed: here with a throwaway key, through the Git
settings of the person who runs `prepare`.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project
from estate_support import ROOT
from mcp_support import AI_USAGE, yaml_edit
from runner_support import (
    fake_runner,
    folders_in,
    git_config,
    manifest_in,
    places_of,
    reason_of,
    turns_of,
    write_plan,
)

sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from signoff_support import ALLOWED_SIGNERS, CODEOWNERS, make_key, signer_line
from verify_support import (
    CANONICAL,
    FOLDER,
    MANIFEST,
    MART,
    MART_SQL,
    MIGRATION,
    git,
    harness,
    steps,
    workspace,
)

from harness.core.loading import parse_yaml

SPEC = MART_SQL.replace(".sql", ".transform.yaml")
REFERENCE = ROOT / "evals" / "reference" / MIGRATION
ANSWER = (REFERENCE / MART_SQL).read_text(encoding="utf-8")
WRONG = ROOT / "tests" / "golden" / "wrong_transforms" / MIGRATION


def wrong_sql(path: Path) -> list[str]:
    """The SQL of a negative test: one mistake away from the answer, and it says which one."""
    return list(parse_yaml(path.read_text(encoding="utf-8")).data["replaces"].values())


def mart(sql: str) -> dict[str, Any]:
    """A turn that writes the mart and names it in the manifest."""
    return {
        "write": {MART_SQL: sql, SPEC: (REFERENCE / SPEC).read_text(encoding="utf-8")},
        "yaml": [[MANIFEST, "transforms", SPEC], [MANIFEST, "target.transform", MART]],
    }


def add_runner(agent: dict[str, Any], data: Any) -> None:
    """Write `agent.runners` of `harness.yaml`."""
    data["agent"].update(agent)


@dataclass(frozen=True, slots=True)
class Rehearsal:
    """The copy, what was in it before the agent came, and what the agent did."""

    copy: Path
    leaks: list[str]
    done: Done
    turns: list[dict[str, Any]]

    def verified(self, iteration: int) -> dict[str, Any]:
        """The evidence of one iteration."""
        (run,) = folders_in(self.copy / ".harness" / "runs")
        path = run / f"iteration-{iteration}" / "verify.json"
        found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return found


@pytest.fixture(scope="module")
def rehearsal(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Rehearsal]:
    """Prepare and run once."""
    outside = tmp_path_factory.mktemp("outside")
    (wrong,) = wrong_sql(WRONG / "round_per_row.yaml")
    nearly = [sql for path in sorted(WRONG.glob("*.yaml")) for sql in wrong_sql(path)]
    assert len(nearly) > 1
    first = {**mart(wrong), "look_for": ["round(sum(gross_amount"]}
    write_plan(outside / "plan", [first, mart(ANSWER)])
    for project in workspace(tmp_path_factory, "rehearsal", drafts=False):
        env = sign_with_a_throwaway_key(project, outside)

        policy = (project.root / AI_USAGE).read_text(encoding="utf-8")
        provider = parse_yaml(policy).data["llm_providers_allowed"][0]["provider"]
        agent = {"runners": {"fake": fake_runner(outside / "plan", provider)}}
        yaml_edit(project.root / "harness.yaml", partial(add_runner, agent))
        # The workspace leaves `.github` out, but the guard of the run reads this file.
        (project.root / ".github").mkdir()
        shutil.copy2(ROOT / CODEOWNERS, project.root / CODEOWNERS)
        git(project.root, "add", "-A")
        git(project.root, "commit", "-q", "-m", "runner and key of the test")
        copy = outside / "copy"
        harness(project, "agent", "prepare", MIGRATION, "--to", str(copy), env=env).ok()
        leaks = places_of(copy, [ANSWER, *nearly])
        there = Project(copy)
        done = harness(there, "agent", "run", MIGRATION, "--runner", "fake", env=env)
        yield Rehearsal(copy, leaks, done, turns_of(outside / "plan"))


def sign_with_a_throwaway_key(project: Project, folder: Path) -> dict[str, str]:
    """Trust a new key for the person who signed G2, and return the settings that sign with it."""
    record = parse_yaml((project.root / FOLDER / "signoffs/G2.yaml").read_text("utf-8")).data
    (principal,) = {item["principal"] for item in record["approvals"]}
    key = make_key(folder, "key")
    (project.root / ALLOWED_SIGNERS).write_text(signer_line(principal, key), encoding="utf-8")
    ssh = ("[gpg]", "\tformat = ssh", "[commit]", "\tgpgsign = true")
    return git_config(folder, *ssh, "[user]", f"\tsigningkey = {key}")


def test_the_copy_does_not_hold_the_answer(rehearsal: Rehearsal) -> None:
    """No file and no Git object, before the agent came. A page of the user docs counts too."""
    assert rehearsal.leaks == []
    assert rehearsal.turns[0]["seen"] == [], "the agent could look it up"


def test_a_wrong_mart_comes_back_with_the_hint_of_parity(rehearsal: Rehearsal) -> None:
    evidence = rehearsal.verified(1)
    assert evidence["status"] == "fail"
    v9 = steps(evidence)["V9"]
    assert v9["status"] == "fail", evidence
    hints = [item["hint"] for item in v9["findings"] if item["severity"] == "error"]
    assert any("round" in hint.lower() for hint in hints), hints
    prompt = rehearsal.turns[1]["prompt"]
    assert "V9" in prompt
    assert any(hint in prompt for hint in hints), "the agent gets the hint, not only a red step"


def test_the_right_mart_ends_the_run_green(rehearsal: Rehearsal) -> None:
    done = rehearsal.done
    assert "Traceback" not in done.text
    assert (reason_of(done.data), done.code) == ("green", 0), done.text
    assert len(rehearsal.turns) == 2
    evidence = rehearsal.verified(2)
    assert evidence["status"] == "pass"
    assert {name: step["status"] for name, step in steps(evidence).items()} == dict.fromkeys(
        CANONICAL, "pass"
    )


def test_a_green_run_approves_nothing(rehearsal: Rehearsal) -> None:
    """The state changes through a request, and G3 stays with a human."""
    (worktree,) = folders_in(rehearsal.copy / ".harness" / "worktrees")
    for root in (rehearsal.copy, worktree):
        assert manifest_in(root)["status"] == "specified"
        assert not (root / FOLDER / "signoffs" / "G3.yaml").exists()
