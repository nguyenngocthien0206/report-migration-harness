"""The Git worktree of one agent run: a branch of its own, without the reference solutions."""

from __future__ import annotations

import shutil
from collections.abc import Sequence
from pathlib import Path

from harness.core.git import changed_files, resolve, run_git

FOLDER = ".harness/worktrees"
HIDDEN = "evals/reference"
LOCAL = (".local/legacy", ".local/drops")
# The rules of the run itself. `harness guard` protects the approved files of the project.
RULES = (".claude/", ".mcp.json", "AGENTS.md", "CLAUDE.md", "agent/", "harness.yaml")


def create(root: Path, run: str, branch: str) -> tuple[Path, str]:
    """Add a worktree of the last commit and return it with that commit."""
    commit = resolve(root, "HEAD")
    folder = root / FOLDER / run
    folder.parent.mkdir(parents=True, exist_ok=True)
    run_git(root, "worktree", "add", "--quiet", "--no-checkout", "-b", branch, str(folder), commit)
    run_git(folder, "sparse-checkout", "set", "--no-cone", "/*", f"!/{HIDDEN}/")
    run_git(folder, "checkout", "--quiet", branch)
    for name in LOCAL:
        if (root / name).is_dir():
            shutil.copytree(root / name, folder / name)
    return folder, commit


def changed_rules(folder: Path, commit: str) -> Sequence[str]:
    """Return the files that set the rules of the run and were changed by it."""
    return [
        path
        for path in changed_files(folder, commit)
        if path.startswith(RULES) or path.startswith(f"{HIDDEN}/")
    ]
