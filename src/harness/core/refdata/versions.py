"""The version of a reference table before a change, and project copies to build it with."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path

from harness.core.git import merge_base, project_at, show_file
from harness.core.oracle import content_digest
from harness.core.project import Project
from harness.core.refdata.data import refdata_files, refdata_named
from harness.errors import ConfigError

LOCAL = ".local"


def digest_of(files: Mapping[str, bytes]) -> str | None:
    """Return one hash for the spec, the CSV and the contract. None: there is no table."""
    if not files:
        return None
    lines = [f"{content_digest(content)}  {path}\n" for path, content in sorted(files.items())]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def base_commit(root: Path, ref: str) -> str:
    """Return the commit that the current branch left `ref` at."""
    try:
        return merge_base(root, ref)
    except ConfigError as error:
        raise ConfigError(
            f"The base `{ref}` cannot be read, so there is nothing to compare with: {error} "
            "Name another one with --base or HARNESS_BASE_REF."
        ) from error


def files_at(before: Project, commit: str, name: str) -> dict[str, bytes]:
    """Return the files of a reference table as a commit holds them. Empty: it had none."""
    if refdata_named(before, name) is None:
        return {}
    found = {path: show_file(before.root, commit, path) for path in refdata_files(before, name)}
    return {path: content for path, content in found.items() if content is not None}


def files_now(project: Project, name: str) -> dict[str, bytes]:
    """Return the files of a reference table in the working tree."""
    return {
        path: (project.root / path).read_bytes()
        for path in refdata_files(project, name)
        if (project.root / path).is_file()
    }


def copy_with(project: Project, folder: Path, name: str, files: dict[str, bytes]) -> Project:
    """Copy the project with another version of one reference table, and nothing else changed."""
    own = set(refdata_files(project, name))
    for path in project.files:
        if path not in own and path not in files:
            _write(folder / path, (project.root / path).read_bytes())
    for path, content in files.items():
        _write(folder / path, content)
    return _linked(project.root, folder)


def copy_at(root: Path, folder: Path, commit: str) -> Project:
    """Copy the project as a commit holds it: its artifacts and its reference data."""
    before = project_at(root, commit)
    for path, artifact in before.artifacts.items():
        _write(folder / path, artifact.text.encode("utf-8"))
    for name in sorted(before.ids("refdata")):
        for path, content in files_at(before, commit, name).items():
            _write(folder / path, content)
    return _linked(root, folder)


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _linked(root: Path, folder: Path) -> Project:
    """The copy reads and writes the databases of the project itself."""
    (folder / LOCAL).symlink_to((root / LOCAL).resolve(), target_is_directory=True)
    return Project.load(folder)


def slug_of(name: str) -> str:
    """Return an id as part of a schema name: `telco_recharge_channel_map`."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower().removeprefix("ref.")).strip("_")
