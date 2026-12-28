"""Which files are protected, and from which migration state (SPEC 9, Appendix C)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.migration import STATES
from harness.core.layout import path_regex
from harness.core.project import Artifact, Project, files_of, texts

# Approved as soon as they are on the base branch, whatever the state of a migration.
APPROVED_ON_BASE = {
    "migrations/*/legacy/**": "It defines what the legacy returns.",
    "inventory/sources/**": "It is a copy of the legacy source.",
    "reconciliations/control_figures/**": "Control figures come from the business.",
    "packs/*/metrics/fixtures/**": "Metric fixtures define the right answer.",
    "governance/**": "Governance changes need an approval.",
    "reference_data/**": "Reference data belongs to its steward.",
    "catalog/contracts/reference/**": "Reference data belongs to its steward.",
}
# Only these people write them, so an agent adds no new file either.
OWNER_ONLY = {
    "reconciliations/control_figures/**": "Control figures come from the business.",
    "governance/**": "Governance belongs to the governance board.",
}
# Read-only for agents too, but CI cannot tell a wrong change from a right one.
AGENT_READ_ONLY = {
    "packs/*/metrics/**": "Metric definitions belong to the pack maintainer.",
    "evals/reference/**": "Reference solutions are for the graders.",
    "standards/waivers.yaml": "Waivers are granted by a human.",
}
# Written by harness commands, never by hand.
HARNESS_ONLY = {
    "build/**": "build/ holds rendered artifacts. Change the neutral spec and render again.",
    "migrations/*/evidence/**": "Evidence is written only by `harness verify`.",
    "migrations/*/signoffs/**": "Sign-off records are written only by `harness signoff`.",
    ".harness/**": "Breaks and the audit log are written only by harness commands.",
    "reference_data/*/*.approval.yaml": "Approvals are written only by `harness refdata`.",
}
# Protected when a manifest cannot be read, because then nobody knows the state.
ORACLE_FOLDERS = {
    "catalog/contracts/**": "The state of its migration is unknown.",
    "ingestion/**": "The state of its migration is unknown.",
    "migrations/*/legacy/**": "The state of its migration is unknown.",
    "reconciliations/**": "The state of its migration is unknown.",
    "transforms/staging/**": "The state of its migration is unknown.",
}
# Blocks of a manifest -> the state from which they are protected.
MANIFEST_BLOCKS = {
    "legacy": "analyzed",
    "target.contract": "specified",
    "parity": "specified",
    "accepted_differences": "specified",
    "reconciliations": "specified",
}

# Not part of `oracle_hash`, but they decide which approved files a migration reads.
INPUT_BLOCKS = {
    "ingestion": "ingestion_ready",
    "target.inputs": "ingestion_ready",
    "transforms": "ingestion_ready",  # only the staging ones
}

# Not part of `oracle_hash` either: without its personas V10 has nothing to compare with (Q-144).
CHECK_BLOCKS = {"security": "specified"}

_REGEX = {
    pattern: path_regex(pattern)
    for rules in (APPROVED_ON_BASE, OWNER_ONLY, AGENT_READ_ONLY, HARNESS_ONLY, ORACLE_FOLDERS)
    for pattern in rules
}


def matching(path: str, rules: dict[str, str]) -> str | None:
    """Return the reason of the first rule whose pattern fits the path."""
    return next((why for pattern, why in rules.items() if _REGEX[pattern].match(path)), None)


def reached(state: str, other: str) -> bool:
    """Tell whether a state on the main path is at or after another one."""
    return STATES.index(state) >= STATES.index(other)


def main_state(data: dict[str, Any]) -> str | None:
    """Return the state on the main path. A blocked migration stays where it was."""
    status = data.get("status")
    if isinstance(status, str) and status in STATES:
        return status
    history = data.get("history")
    for entry in reversed(history if isinstance(history, list) else []):
        before = entry.get("from") if isinstance(entry, dict) else None
        if isinstance(before, str) and before in STATES:
            return before
    return None


def protected_by_state(project: Project, only: Artifact | None = None) -> dict[str, str]:
    """Return every file that the state of a migration protects, with the reason."""
    found: dict[str, str] = {}
    for manifest in [only] if only else project.of("manifest"):
        state = main_state(manifest.data)
        if state is None:
            for path in project.files:
                reason = matching(path, ORACLE_FOLDERS)
                if reason:
                    found.setdefault(path, reason)
            continue
        name = manifest.data.get("id")
        for since, path in used_files(project, manifest):
            if reached(state, since):
                found.setdefault(path, f"Approved for {name}, which is in state `{state}`.")
    return found


def reserved_ids(project: Project) -> dict[tuple[str, str], set[str]]:
    """Return kind and id of everything approved, with its files.

    A second file with the same id would take the place of the approved one.
    """
    found: dict[tuple[str, str], set[str]] = {}
    paths = set(protected_by_state(project))
    for manifest in project.of("manifest"):
        state = main_state(manifest.data) or STATES[-1]
        if reached(state, "extracted"):
            paths.add(manifest.path)
        if reached(state, "specified"):
            # An id without a file is generated. A file with that id overrides it (SPEC 25.1).
            for name in texts(manifest.data, "reconciliations.*"):
                found.setdefault(("recon", name), set())
    for path in paths:
        artifact = project.artifacts.get(path)
        if artifact:
            for name in texts(artifact.data, "id"):
                found.setdefault((artifact.kind, name), set()).add(path)
    return found


def closed_folders(project: Project) -> dict[str, str]:
    """Return legacy folders that accept no new file, with the reason."""
    return {
        f"{manifest.folder}/legacy/": "The legacy side of this migration is already approved."
        for manifest in project.of("manifest")
        if reached(main_state(manifest.data) or STATES[-1], "analyzed")
    }


def drafts(project: Project) -> set[str]:
    """Return legacy files that may still be written, although the rest of the folder may not."""
    return {
        path
        for manifest in project.of("manifest")
        if (state := main_state(manifest.data))
        for since, path in _legacy_files(project, manifest)
        if since == "analyzed" and not reached(state, since)
    }


def _legacy_files(project: Project, manifest: Artifact) -> Iterator[tuple[str, str]]:
    """Yield the legacy side. Emulation and snapshots are drafted after the extraction."""
    later = {
        name
        for field in ("emulation", "snapshot")
        for name in files_of(manifest.data, f"legacy.oracle.{field}", manifest.folder)
    }
    folder = f"{manifest.folder}/legacy/"
    for path in project.files:
        if path.startswith(folder):
            draft = path in later or path.startswith(f"{folder}snapshot/")
            yield "analyzed" if draft else "extracted", path


def used_files(project: Project, manifest: Artifact) -> Iterator[tuple[str, str]]:
    """Yield state and path of the files a migration uses."""

    def contracts(data: Any, pattern: str) -> Iterator[str]:
        for name in texts(data, pattern):
            for contract in project.named("contract", name):
                yield contract.path

    yield from _legacy_files(project, manifest)
    for path in contracts(manifest.data, "legacy.contract"):
        yield "analyzed", path
    for path in contracts(manifest.data, "target.inputs.*"):
        yield "ingestion_ready", path
    for name in files_of(manifest.data, "ingestion.*"):
        yield "ingestion_ready", name
        spec = project.artifacts.get(name)
        for pattern in ("source.contract", "landing.contract"):
            for path in contracts(spec.data if spec else {}, pattern):
                yield "ingestion_ready", path
    for name in files_of(manifest.data, "transforms.*"):
        spec = project.artifacts.get(name)
        if name.startswith("transforms/staging/") and spec:
            yield "ingestion_ready", name
            for file in files_of(spec.data, "sql", spec.folder):
                yield "ingestion_ready", file
            for path in contracts(spec.data, "output.contract"):
                yield "ingestion_ready", path
    for path in contracts(manifest.data, "target.contract"):
        yield "specified", path
    for recon in used_recons(project, manifest):
        yield "specified", recon.path


def used_recons(project: Project, manifest: Artifact) -> list[Artifact]:
    """Return the hand-written recon specs of a migration. Generated ones have no file."""
    names = sorted(set(texts(manifest.data, "reconciliations.*")))
    return [recon for name in names for recon in project.named("recon", name)]
