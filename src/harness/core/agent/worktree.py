"""The folders of one agent run: where the agent works, and where its work is judged.

The agent owns its worktree, with the Git index, the ignored files and the source data in it. So
nothing there is trusted: the files are copied into a fresh checkout of the commit that the run
started from, next to source data from the main checkout, and only that copy is checked (SPEC 16.6).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from threading import Lock

from harness.core.git import (
    LINK,
    MODULE,
    blob_id,
    blobs_of,
    resolve,
    run_git,
    show_file,
    write_blobs,
)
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
    """Return a fresh checkout of the commit with the files of the agent in it.

    The agent can change the settings of the repository, and with them what Git shows and runs. So
    this is a clone, which takes the objects and branches but no settings, filters, hooks or
    replacements.
    """
    folder = root / JUDGES / run
    discard(root, run)
    folder.parent.mkdir(parents=True, exist_ok=True)
    clone = ("clone", "--quiet", "--shared", "--no-checkout", "--template=")
    run_git(root, *NO_HOOKS, *clone, str(root), str(folder))
    run_git(folder, "update-ref", "--no-deref", "HEAD", commit)
    run_git(folder, "read-tree", commit)
    blobs = blobs_of(folder, commit)
    write_blobs(folder, blobs, folder)
    _take_over(work, folder, blobs)
    # What Git ignores would be there without the guard seeing it, so it does not count.
    run_git(folder, "clean", "-ffdXq")
    _source_data(root, folder)
    return folder


def changes(folder: Path, commit: str) -> list[str]:
    """Return the files of the checkout that are not those of the commit, by their content."""
    blobs = blobs_of(folder, commit)
    found, seen = [], set()
    for path, kind in _files(folder):
        seen.add(path)
        mode, blob = blobs.get(path, ("", ""))
        link = stat.S_ISLNK(kind)
        content = os.fsencode((folder / path).readlink()) if link else (folder / path).read_bytes()
        if (mode == LINK) != link or blob_id(content, blob) != blob:
            found.append(path)
    gone = [path for path in blobs if path not in seen and not _left_out(path)]
    return sorted([*found, *(path for path in gone if blobs[path][0] != MODULE)])


def fingerprint(folder: Path) -> dict[str, str]:
    """Return the hash of everything that verify reads, to see whether somebody touched it."""
    places = [path for path, kind in _files(folder) if stat.S_ISREG(kind)]
    for name in LOCAL:
        files = sorted((folder / name).rglob("*"))
        places += [path.relative_to(folder).as_posix() for path in files if path.is_file()]
    return {path: hashlib.sha256((folder / path).read_bytes()).hexdigest() for path in places}


def discard(root: Path, run: str) -> None:
    """Remove the checkout of the judge."""
    folder = root / JUDGES / run
    if folder.exists():
        shutil.rmtree(folder)


def return_evidence(judge: Path, work: Path, folder: str) -> None:
    """Put the evidence of the judge in the worktree, for the agent and the reviewer."""
    source, target = judge / folder / "evidence", work / folder / "evidence"
    if target.is_symlink() or target.is_file():
        target.unlink()
    elif target.is_dir():
        shutil.rmtree(target)
    if source.is_dir():
        shutil.copytree(source, target)


def changed_rules(changed: Sequence[str]) -> list[str]:
    """Return the files that set the rules of the run and were changed by it."""
    return [path for path in changed if path.startswith(RULES) or path.startswith(f"{HIDDEN}/")]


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


def _left_out(path: str) -> bool:
    return path.partition("/")[0] in LEFT_OUT or EVIDENCE.match(path) is not None


def _take_over(work: Path, folder: Path, blobs: Mapping[str, tuple[str, str]]) -> None:
    """Make the files of the checkout those of the agent. The index of its worktree is not read."""
    wanted = dict(_files(work))
    for path in blobs:
        if path not in wanted and not path.startswith(f"{HIDDEN}/") and not _left_out(path):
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
            if target.is_file() and _same_text(source, target):
                continue  # Git may write other line ends than it keeps
            if target.is_symlink():
                target.unlink()
            elif target.is_dir():  # it held files that the agent removed
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target, follow_symlinks=False)


def _same_text(one: Path, other: Path) -> bool:
    first, second = one.read_bytes(), other.read_bytes()
    return first == second or first.replace(b"\r\n", b"\n") == second.replace(b"\r\n", b"\n")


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
