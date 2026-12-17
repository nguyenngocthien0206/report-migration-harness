"""Reads commits and changes of the Git repository that holds the project."""

from __future__ import annotations

import subprocess
from pathlib import Path

from harness.core.layout import kind_of
from harness.core.loading import decode
from harness.core.project import Project
from harness.errors import ConfigError, InfrastructureError


def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        result = subprocess.run(  # noqa: S603 - no shell, and a ref cannot act as an option
            ["git", *args],  # noqa: S607 - the Git the user runs
            cwd=root,
            input=stdin,
            capture_output=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise InfrastructureError(f"Git does not run: {error}") from error
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip()
        raise ConfigError(f"`git {args[0]}` failed in {root}: {detail}")
    return result.stdout


def _names(output: bytes) -> list[str]:
    return [name.decode("utf-8", "surrogateescape") for name in output.split(b"\0") if name]


def resolve(root: Path, ref: str) -> str:
    """Return the commit of a branch, tag or id."""
    query = ("rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
    try:
        return _git(root, *query).decode().strip()
    except ConfigError as error:
        raise ConfigError(f"Git knows no commit `{ref}` in {root}.") from error


def merge_base(root: Path, ref: str) -> str:
    """Return the commit where the current branch left another one."""
    commit = resolve(root, ref)
    try:
        return _git(root, "merge-base", commit, "HEAD").decode().strip()
    except ConfigError as error:
        raise ConfigError(
            f"`{ref}` and the current branch share no history. A shallow clone lacks it."
        ) from error


def changed_files(root: Path, commit: str) -> list[str]:
    """Return files that differ from a commit, also when not committed yet. Renames give both."""
    diff = ("diff", "--name-only", "--no-renames", "--no-ext-diff", "--relative", "-z", commit)
    found = {
        *_names(_git(root, *diff, "--")),  # working tree
        *_names(_git(root, *diff, "HEAD", "--")),  # committed, even if undone in the working tree
        *_names(_git(root, "ls-files", "--others", "--exclude-standard", "-z")),
    }
    return sorted(found)


def project_at(root: Path, commit: str) -> Project:
    """Return the project as it was in a commit."""
    blobs: dict[str, str] = {}
    for entry in _names(_git(root, "ls-tree", "-r", "-z", commit)):
        meta, _, path = entry.partition("\t")
        _, kind, blob = meta.split()
        if kind == "blob":
            blobs[path] = blob
    wanted = {blob for path, blob in blobs.items() if kind_of(path)}
    contents = _read_blobs(root, sorted(wanted))
    return Project.build(root, blobs, lambda path: decode(contents[blobs[path]]))


def _read_blobs(root: Path, blobs: list[str]) -> dict[str, bytes]:
    output = _git(root, "cat-file", "--batch", stdin="".join(f"{b}\n" for b in blobs).encode())
    contents: dict[str, bytes] = {}
    position = 0
    while position < len(output):
        end = output.index(b"\n", position)
        blob, _, size = output[position:end].decode().split()
        start = end + 1
        contents[blob] = output[start : start + int(size)]
        position = start + int(size) + 1
    return contents
