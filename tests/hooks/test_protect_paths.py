"""Solved when: the hook protocol test passes (`guard-hook-ok` / `guard-hook-block`, SPEC 16.4).

Runs the real hook script. `uv` is a small script placed first on PATH: it either gives a fixed
answer or runs the real `harness` command of this environment.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from git_repo import (
    BUNDLE,
    EVIDENCE,
    FIGURES,
    FOLDER,
    LEGACY,
    MANIFEST,
    MART_SQL,
    PIPELINE,
    RECON_L4,
    SIGNOFF,
    TARGET,
    Bases,
    GitRepo,
    clean_env,
)

SETTINGS = ".claude/settings.local.json"
BUILD_SETTINGS = '{"env": {"HARNESS_MODE": "build"}}'
NEW_LEGACY = f"{FOLDER}/legacy/emulation.sql"

OK = "echo guard-hook-ok\nexit 0"
BLOCK = "echo 'guard-hook-block: the owner approved this file' >&2\nexit 2"
# The CLI is missing, broken or too old. None of these is an answer.
UNAVAILABLE = {
    "command fails": "exit 1",
    "usage error": "echo 'No such command' >&2\nexit 2",
    "success without the word": "exit 0",
    "block on the wrong stream": "echo guard-hook-block\nexit 2",
    "ok on the wrong stream": "echo guard-hook-ok >&2\nexit 0",
    "ok with a failure": "echo guard-hook-ok\nexit 1",
    "block with success": "echo guard-hook-block >&2\nexit 0",
}


@dataclass
class Hook:
    """The hook script, a project, and a folder with the programs the hook may find."""

    script: Path
    repo: GitRepo
    bin: Path
    env: dict[str, str] = field(default_factory=dict)

    @property
    def log(self) -> Path:
        return self.bin / "calls.log"

    def uv(self, body: str) -> None:
        path = self.bin / "uv"
        path.write_text(f'#!/bin/sh\necho "$@" >> "{self.log}"\n{body}\n', encoding="utf-8")
        path.chmod(0o755)

    def send(self, tool_input: dict[str, str]) -> subprocess.CompletedProcess[str]:
        env = {
            **clean_env(),
            "PATH": str(self.bin),
            "CLAUDE_PROJECT_DIR": str(self.repo.root),
            **self.env,
        }
        return subprocess.run(
            [str(self.bin / "bash"), str(self.script)],
            input=json.dumps({"tool_name": "Edit", "tool_input": tool_input}),
            cwd=self.repo.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )

    def blocks(self, path: str) -> bool:
        """Ask for an absolute path, as Claude Code does. Any result but 0 and 2 is a failure."""
        result = self.send({"file_path": str(self.repo.root / path)})
        assert result.returncode in {0, 2}, result.stderr
        if result.returncode == 2:
            assert path in result.stderr, "the agent needs to know which file"
        return result.returncode == 2


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def hook_at(bases: Bases, repo_root: Path, tmp_path: Path) -> Callable[[str], Hook]:
    def build(state: str) -> Hook:
        folder = tmp_path / "bin"
        folder.mkdir()
        # Only these programs, so that the real `uv` is not found by accident.
        for name in ("bash", "sh", "git", "python3"):
            found = shutil.which(name)
            assert found, f"{name} is needed by the hook"
            (folder / name).symlink_to(os.path.realpath(found))
        script = repo_root / ".claude" / "hooks" / "protect-paths.sh"
        return Hook(script, bases.copy(state, tmp_path / "repo"), folder)

    return build


@pytest.fixture
def hook(hook_at: Callable[[str], Hook]) -> Hook:
    return hook_at("approved")


# --- protocol -------------------------------------------------------------------------------------


def test_block_answer_blocks_and_shows_the_reason(hook: Hook) -> None:
    """Even for a file that the static list does not know."""
    hook.uv(BLOCK)
    result = hook.send({"file_path": str(hook.repo.root / MART_SQL)})
    assert result.returncode == 2
    assert "the owner approved this file" in result.stderr
    assert MART_SQL in result.stderr


def test_ok_answer_allows(hook: Hook) -> None:
    """The state-aware answer wins over the static list."""
    hook.uv(OK)
    assert not hook.blocks(MART_SQL)
    assert not hook.blocks(LEGACY)


def test_hook_asks_the_documented_command(hook: Hook) -> None:
    hook.uv(OK)
    hook.blocks(PIPELINE)
    (call,) = hook.log.read_text(encoding="utf-8").splitlines()
    assert call.endswith(f"harness guard --hook --path {PIPELINE}")


def test_notebook_path_is_checked(hook: Hook) -> None:
    hook.uv(BLOCK)
    assert hook.send({"notebook_path": str(hook.repo.root / "a.ipynb")}).returncode == 2


def test_tool_without_a_path_is_allowed(hook: Hook) -> None:
    hook.uv(BLOCK)
    assert hook.send({"command": "ls"}).returncode == 0


def test_path_outside_the_project_is_allowed(hook: Hook, tmp_path: Path) -> None:
    hook.uv(BLOCK)
    assert hook.send({"file_path": str(tmp_path / "notes.md")}).returncode == 0


def test_a_link_outside_the_project_is_judged_by_its_target(hook: Hook, tmp_path: Path) -> None:
    """Without `uv`, so the static list answers."""
    to_file, to_folder, elsewhere = (tmp_path / name for name in ("a.sql", "legacy", "b.md"))
    to_file.symlink_to(hook.repo.root / LEGACY)
    to_folder.symlink_to((hook.repo.root / BUNDLE).parent)
    elsewhere.symlink_to(tmp_path / "notes.md")
    for path, oracle in ((to_file, LEGACY), (to_folder / Path(BUNDLE).name, BUNDLE)):
        result = hook.send({"file_path": str(path)})
        assert result.returncode == 2, path
        assert oracle in result.stderr
    assert hook.send({"file_path": str(elsewhere)}).returncode == 0


def test_a_failing_hook_blocks_the_call(repo_root: Path) -> None:
    """A crash or timeout of a PreToolUse hook lets the call through unless the settings say so."""
    settings = json.loads((repo_root / ".claude" / "settings.json").read_text(encoding="utf-8"))
    hooks = [hook for entry in settings["hooks"]["PreToolUse"] for hook in entry["hooks"]]
    assert hooks
    assert all(hook.get("onFailure") == "block" for hook in hooks)


# --- files that only commands write, and the guardrails themselves --------------------------------


@pytest.mark.parametrize("path", [EVIDENCE, SIGNOFF, "build/dbt/models/mart.sql"])
def test_command_output_is_blocked_whatever_the_cli_says(hook: Hook, path: str) -> None:
    hook.uv(OK)
    assert hook.blocks(path)


@pytest.mark.parametrize(
    "path", [SETTINGS, ".claude/settings.json", ".claude/hooks/protect-paths.sh", ".claude/mode.sh"]
)
def test_agent_never_edits_its_own_guardrails(hook: Hook, path: str) -> None:
    hook.uv(OK)
    hook.env = {"HARNESS_MODE": "build", "HARNESS_ALLOW_SPEC_EDIT": "1"}
    assert hook.blocks(path)


# --- mode -----------------------------------------------------------------------------------------


def test_build_mode_from_the_environment(hook: Hook) -> None:
    hook.uv(BLOCK)
    hook.env = {"HARNESS_MODE": "build"}
    assert not hook.blocks(BUNDLE)
    assert not hook.blocks(TARGET)


def test_build_mode_from_the_settings_file(hook: Hook) -> None:
    hook.uv(BLOCK)
    hook.repo.write(SETTINGS, BUILD_SETTINGS)
    assert not hook.blocks(BUNDLE)


@pytest.mark.parametrize("mode", ["runtime", ""])
def test_environment_wins_over_the_settings_file(hook: Hook, mode: str) -> None:
    hook.uv(BLOCK)
    hook.repo.write(SETTINGS, BUILD_SETTINGS)
    hook.env = {"HARNESS_MODE": mode}
    assert hook.blocks(BUNDLE)


def test_spec_is_protected_in_build_mode(hook: Hook) -> None:
    hook.uv(OK)
    hook.env = {"HARNESS_MODE": "build"}
    assert hook.blocks("docs/SPEC.md")
    assert hook.blocks("docs/DECISIONS.md")
    hook.env["HARNESS_ALLOW_SPEC_EDIT"] = "1"
    assert not hook.blocks("docs/SPEC.md")


# --- fallback -------------------------------------------------------------------------------------


def check_fallback(hook: Hook) -> None:
    """Approved oracles are blocked. New files and other work are not."""
    assert hook.blocks(BUNDLE)
    assert hook.blocks(TARGET), "nobody could say that it is still a draft"
    assert not hook.blocks(MART_SQL)
    assert not hook.blocks(NEW_LEGACY)


@pytest.mark.parametrize("answer", UNAVAILABLE.values(), ids=UNAVAILABLE.keys())
def test_static_rules_apply_when_the_cli_gives_no_answer(hook: Hook, answer: str) -> None:
    hook.uv(answer)
    check_fallback(hook)
    assert len(hook.log.read_text(encoding="utf-8").splitlines()) == 4


def test_static_rules_apply_without_uv(hook: Hook) -> None:
    check_fallback(hook)
    assert hook.blocks(LEGACY)
    assert hook.blocks(FIGURES)


# --- with the real command ------------------------------------------------------------------------


def use_the_real_command(hook: Hook) -> None:
    """`uv run --quiet harness ARGS` becomes the `harness` script of this environment."""
    script = Path(sys.executable).parent / "harness"
    hook.uv(f'shift 3\nexec "{script}" "$@"')


def test_approved_oracle_is_blocked_by_its_state(hook: Hook) -> None:
    """SPEC 24 criterion 8. The static list does not know target contracts and recon specs."""
    use_the_real_command(hook)
    assert hook.blocks(TARGET)
    assert hook.blocks(RECON_L4)
    assert hook.blocks(BUNDLE)
    assert not hook.blocks(MART_SQL)
    assert not hook.blocks(MANIFEST)


def test_draft_is_allowed_by_its_state(hook_at: Callable[[str], Hook]) -> None:
    """The static list would block the legacy contract, because it is on the base."""
    hook = hook_at("extracted")
    assert hook.blocks(LEGACY)
    use_the_real_command(hook)
    assert not hook.blocks(LEGACY)
    assert not hook.blocks(TARGET)
    assert hook.blocks(BUNDLE)
