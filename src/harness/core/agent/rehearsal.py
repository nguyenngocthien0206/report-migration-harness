"""`harness agent prepare`: a copy of the project in which an agent does a solved migration again.

The copy holds everything that an agent may know, and nothing that gives the answer away: no
history, no reference solution, no tests, no evidence, no mart. It stands outside the project,
because an agent that can read the folder above would find the answer there.
"""

from __future__ import annotations

import io
import shutil
import tarfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.core.git import run_git
from harness.core.governance.gate import project_judge
from harness.core.loading import load_document
from harness.core.oracle import find_migration, oracle_hash, recorded_hash
from harness.core.project import Artifact, Project, files_of
from harness.core.standards.rules.presentation import WRONG_TRANSFORMS
from harness.core.verify.scope import EVIDENCE
from harness.core.writing import to_yaml, write_text
from harness.errors import CheckFailedError, ConfigError, HarnessError

STATE = "specified"
# What gives an answer away, or is of no use without it.
LEFT_OUT = ("evals/", "tests/", "demo/", "docs/examples/", "docs/problems/", "PROGRESS.md")
LOCAL = (".local/legacy", ".local/drops")  # synthetic sources; the target is built again
HEADER = "copy for a rehearsal, made by `harness agent prepare`"
GATE = "G2"
SIGNOFFS = "signoffs"
NO_HOOKS = ("-c", "core.hooksPath=/dev/null")


@dataclass(frozen=True, slots=True)
class Rehearsal:
    """The copy that was made."""

    folder: Path
    migration: str
    removed: tuple[str, ...]
    problems: tuple[str, ...]  # why the sign-off of the target does not count in the copy


def default_folder(root: Path, migration: str) -> Path:
    """Return the folder of a copy when nobody names one: next to the project, not inside it."""
    return root.parent / f"{root.name}-{migration.lower()}"


def prepare(root: Path, migration: str, target: Path, environ: Mapping[str, str]) -> Rehearsal:
    """Copy the last commit of the project without the answer, and commit it as a new project.

    The commit has the identity and the signature of the person who runs this: a sign-off counts
    only when its approver signed the commit that holds it (D-041), also in the copy.
    """
    project = Project.load(root)
    manifest = find_migration(project, migration)
    history = [entry for entry in manifest.data.get("history") or [] if isinstance(entry, dict)]
    if STATE not in [entry.get("to") for entry in history]:
        raise ConfigError(f"{migration} was never `{STATE}`, so there is nothing to rehearse.")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ConfigError(f"{target} is not empty. Name another folder with --to.")
    removed = _answer(project, manifest)
    left_out = (*LEFT_OUT, f"{manifest.folder}/{EVIDENCE}/", *removed)
    try:
        _extract(root, target, left_out)
        before = _before(manifest.data, removed)
        write_text(target / manifest.path, to_yaml(before, HEADER))
        _drop_later_records(target / manifest.folder, before["history"])
        _keep_wrong(root, target)
        for name in LOCAL:
            if (root / name).is_dir():
                shutil.copytree(root / name, target / name)
        _check(target, migration)
        run_git(target, "init", "--quiet", "--initial-branch=main")
        run_git(target, "add", "--all")
        message = f"chore: {migration} at `{STATE}`, for a rehearsal"
        run_git(target, *NO_HOOKS, "commit", "--quiet", "-m", message)
        # The work goes to a branch, so `main` stays what was approved.
        run_git(target, "switch", "--quiet", "--create", f"rehearsal/{migration.lower()}")
    except (HarnessError, OSError):
        shutil.rmtree(target, ignore_errors=True)  # it was empty: a second try starts clean
        raise
    return Rehearsal(
        target, migration, tuple(sorted(removed)), _unsigned(target, migration, environ)
    )


def _unsigned(target: Path, migration: str, environ: Mapping[str, str]) -> tuple[str, ...]:
    """Return why the sign-off of the target does not count in the copy."""
    project = Project.load(target)
    try:
        judge = project_judge(project, environ, datetime.now(UTC))
        verdict = judge.verdict(find_migration(project, migration), GATE)
    except HarnessError as error:  # `enterprise` reads the reviews on the forge; a copy has none
        return (str(error),)
    return () if verdict is None or verdict.valid else tuple(verdict.problems)


def _answer(project: Project, manifest: Artifact) -> list[str]:
    """Return the spec and the SQL of the mart that the migration builds."""
    wanted = (manifest.data.get("target") or {}).get("transform")
    found = project.by_id("transform").get(str(wanted))
    if found is None:
        raise ConfigError(f"{manifest.path} names no transform in `target.transform`.")
    return [found.path, *files_of(found.data, "sql", found.folder)]


def _extract(root: Path, target: Path, left_out: tuple[str, ...]) -> None:
    """Write the tracked files of the last commit. Changes that are not committed stay behind."""
    archive = io.BytesIO(run_git(root, "archive", "--format=tar", "HEAD"))
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=archive) as files:
        members = [
            item
            for item in files.getmembers()
            if not f"{item.name}/".startswith(left_out) and not item.name.startswith(left_out)
        ]
        files.extractall(target, members, filter="data")


def _before(data: Mapping[str, Any], removed: list[str]) -> dict[str, Any]:
    """Return the manifest as it was when the target was approved."""
    history = list(data["history"])
    last = max(number for number, entry in enumerate(history) if entry.get("to") == STATE)
    target = {key: value for key, value in data["target"].items() if key != "transform"}
    return {
        **data,
        "status": STATE,
        "history": history[: last + 1],
        "transforms": [name for name in data.get("transforms") or [] if name not in removed],
        "target": target,
    }


def _drop_later_records(folder: Path, history: list[dict[str, Any]]) -> None:
    """Remove the sign-offs that the kept history does not name.

    G3 and later approve files that the copy leaves out, such as the evidence.
    """
    kept = {str(entry["signoff"]) for entry in history if entry.get("signoff")}
    for path in sorted((folder / SIGNOFFS).glob("*")):
        if path.relative_to(folder).as_posix() not in kept:
            path.unlink()


def _keep_wrong(root: Path, target: Path) -> None:
    """Keep what LGC-003 reads of the wrong transforms. Their SQL is the answer but for one rule."""
    for number, path in enumerate(sorted((root / WRONG_TRANSFORMS).glob("*/*.yaml")), 1):
        data = load_document(path).data
        kept = {key: data[key] for key in ("migration", "covers") if key in data}
        # The name of the file tells the mistake too.
        folder = target / path.parent.relative_to(root)
        write_text(folder / f"wrong_{number}.yaml", to_yaml(kept, HEADER))


def _check(target: Path, migration: str) -> None:
    """The approval must still hold, or the rehearsal would start with a red step."""
    project = Project.load(target)
    manifest = find_migration(project, migration)
    approved = recorded_hash(manifest)
    if approved is None or approved.value != oracle_hash(project, manifest, approved.state):
        raise CheckFailedError(
            f"The approved oracle of {migration} is not what the last commit holds. "
            f"Run: harness state show {migration}"
        )
