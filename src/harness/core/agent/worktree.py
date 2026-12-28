"""The folders of one agent run: where the agent works, and where its work is judged.

The agent owns its worktree, with the Git index, the ignored files and the source data in it. So
nothing there is trusted: the files are copied into a fresh checkout of the commit that the run
started from, next to source data from the main checkout, and only that copy is checked (SPEC 16.6).
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Iterator, Sequence
from pathlib import Path
from threading import Lock

from harness.core.git import changed_files, resolve, run_git, show_file, tracked_files
from harness.core.layout import path_regex
from harness.core.loading import decode, load_document, parse_yaml
from harness.errors import RefusedError

FOLDER = ".harness/worktrees"
JUDGES = ".harness/judges"
HIDDEN = "evals/reference"
LOCAL = (".local/legacy", ".local/drops")
# What decides how the work is judged. `harness guard` protects the approved files of a migration.
RULES = (
    ".claude/",
    ".gitattributes",
    ".gitignore",
    ".mcp.json",
    "AGENTS.md",
    "CLAUDE.md",
    "agent/",
    "governance/",
    "harness.yaml",
    "inventory/",
    "packs.lock",
    "packs/",
    "platforms/",
    "standards/",
)
# Never taken over from the agent: made by tools, or written by the judge itself.
LEFT_OUT = frozenset({".git", ".harness", ".local", ".venv", "build"})
CACHES = frozenset({"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"})
EVIDENCE = path_regex("migrations/*/evidence/**")
NO_HOOKS = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")
_GIT = Lock()  # two runs of a batch cannot change the Git configuration at the same time


def create(root: Path, run: str, branch: str) -> tuple[Path, str]:
    """Add the worktree of the agent, from the last commit, and return it with that commit."""
    commit = resolve(root, "HEAD")
    folder = root / FOLDER / run
    folder.parent.mkdir(parents=True, exist_ok=True)
    add = ("worktree", "add", "--quiet", "--no-checkout", "-b", branch, str(folder), commit)
    with _GIT:
        run_git(root, *NO_HOOKS, *add)
        run_git(folder, "sparse-checkout", "set", "--no-cone", "/*", f"!/{HIDDEN}/")
        run_git(folder, *NO_HOOKS, "checkout", "--quiet", branch)
    _source_data(root, folder)
    return folder, commit


def judged(root: Path, run: str, commit: str, work: Path) -> Path:
    """Return a fresh checkout of the commit with the files of the agent in it."""
    folder = root / JUDGES / run
    discard(root, run)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with _GIT:
        run_git(root, *NO_HOOKS, "worktree", "add", "--quiet", "--detach", str(folder), commit)
    _take_over(work, folder)
    # What Git ignores would be there without the guard seeing it, so it does not count.
    run_git(folder, "clean", "-ffdXq")
    _source_data(root, folder)
    return folder


def discard(root: Path, run: str) -> None:
    """Remove the checkout of the judge."""
    folder = root / JUDGES / run
    if folder.exists():
        with _GIT:
            run_git(root, "worktree", "remove", "--force", str(folder))


def return_evidence(judge: Path, work: Path, folder: str) -> None:
    """Put the evidence of the judge in the worktree, for the agent and the reviewer."""
    source, target = judge / folder / "evidence", work / folder / "evidence"
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    if source.is_dir():
        shutil.copytree(source, target)


def changed_rules(folder: Path, commit: str) -> Sequence[str]:
    """Return the files that set the rules of the run and were changed by it."""
    return [
        path
        for path in changed_files(folder, commit)
        if path.startswith(RULES) or path.startswith(f"{HIDDEN}/")
    ]


def budget_changed(folder: Path, commit: str, manifest: str) -> bool:
    """Tell whether the run changed the budget of V11. A person may do that, with a review."""
    before = show_file(folder, commit, manifest)
    file = folder / manifest
    if before is None or not file.is_file():
        return before is not None
    old, new = parse_yaml(decode(before)).data, load_document(file).data
    return bool(old.get("performance") != new.get("performance"))


def _source_data(root: Path, folder: Path) -> None:
    for name in LOCAL:
        if (root / name).is_dir():
            shutil.copytree(root / name, folder / name, dirs_exist_ok=True)


def _take_over(work: Path, folder: Path) -> None:
    """Make the files of the checkout those of the agent. The index of its worktree is not read."""
    wanted = dict(_files(work))
    for path in tracked_files(folder):
        if path not in wanted and not path.startswith(f"{HIDDEN}/") and not EVIDENCE.match(path):
            (folder / path).unlink(missing_ok=True)
    for path, kind in wanted.items():
        source, target = work / path, folder / path
        if ".git" in Path(path).parts:
            raise RefusedError(f"{path}: a repository inside the project hides its files.")
        if stat.S_ISLNK(kind):
            if not target.is_symlink() or target.readlink() != source.readlink():
                raise RefusedError(f"{path}: a link is no file, and its target can change later.")
        elif not stat.S_ISREG(kind):
            raise RefusedError(f"{path}: this is no regular file.")
        elif any(parent.is_symlink() for parent in _parents(target, folder)):
            raise RefusedError(f"{path}: a folder of the project was a link, and now holds files.")
        else:
            if target.is_symlink():
                target.unlink()
            elif target.is_dir():  # it held files that the agent removed
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target, follow_symlinks=False)


def _files(work: Path) -> Iterator[tuple[str, int]]:
    """Yield every file and link of the worktree that counts, with its kind."""
    for place, folders, names in os.walk(work, followlinks=False):
        here = Path(place)
        if here == work:
            folders[:] = [name for name in folders if name not in LEFT_OUT]
            names = [name for name in names if name not in LEFT_OUT]
        folders[:] = sorted(name for name in folders if name not in CACHES)
        links = [name for name in folders if (here / name).is_symlink()]
        for name in sorted([*names, *links]):
            path = (here / name).relative_to(work).as_posix()
            if not EVIDENCE.match(path):
                yield path, (here / name).lstat().st_mode


def _parents(target: Path, folder: Path) -> Iterator[Path]:
    parent = target.parent
    while parent != folder:
        yield parent
        parent = parent.parent
