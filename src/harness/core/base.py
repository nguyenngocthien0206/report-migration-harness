"""The base branch: the version of the project that humans approved.

An agent can commit to a local branch of any name. So the branch of the remote counts before the
local one, and a run names the commit itself in `HARNESS_BASE_REF`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from harness.core.git import project_at, resolve, show_file
from harness.core.loading import decode
from harness.core.modes import setting
from harness.core.project import Project
from harness.errors import ConfigError

BASES = ("refs/remotes/origin/main", "refs/heads/main")


# The commit that counts while one tool of an agent runs; `()` when nobody fixed it.
_PINNED: ContextVar[tuple[str | None, ...]] = ContextVar("harness_base", default=())


@contextmanager
def pinned(base: Base | None) -> Iterator[None]:
    """Use this base for everything inside, whatever the branches say by now."""
    token = _PINNED.set((base.commit if base is not None else None,))
    try:
        yield
    finally:
        _PINNED.reset(token)


def base_commit(root: Path, environ: Mapping[str, str]) -> str | None:
    """Return the commit of the base branch, None without Git or without that branch."""
    if fixed := _PINNED.get():
        return fixed[0]
    named = setting(root, "HARNESS_BASE_REF", environ)
    for ref in (named,) if named else BASES:
        try:
            return resolve(root, ref)
        except ConfigError:
            continue
    return None


@dataclass(frozen=True, slots=True)
class Base:
    """The project as the base branch has it."""

    project: Project
    commit: str

    def text(self, path: str) -> str | None:
        """Return a text file of the base, None when it has no such file."""
        content = show_file(self.project.root, self.commit, f"./{path}")
        return decode(content) if content is not None else None


def base_of(root: Path, environ: Mapping[str, str]) -> Base | None:
    """Return the base branch as it is now."""
    commit = base_commit(root, environ)
    return _read(root, commit) if commit is not None else None


@lru_cache(maxsize=2)
def _read(root: Path, commit: str) -> Base:
    """Read a commit once: it never changes, and it takes seconds."""
    return Base(project_at(root, commit), commit)
