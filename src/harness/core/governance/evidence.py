"""What a gate reviews: the evidence files of a sign-off and their hashes (SPEC 27.1, 27.2)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator

from harness.core.oracle import file_digest
from harness.core.project import Artifact, Project
from harness.core.protection import used_files, used_recons

FIGURES = "reconciliations/control_figures/"

GATE_STATE = {
    "G1": "analyzed",
    "G2": "specified",
    "G3": "verified",
    "G4": "approved",
    "G5": "cut_over",
    "G6": "retired",
}
# Which states of `used_files` each gate approves.
REVIEWED = {
    "G1": ("extracted", "analyzed"),
    "G2": ("ingestion_ready", "specified"),
}


def default_evidence(
    project: Project,
    manifest: Artifact,
    gate: str,
    exists: Callable[[str], bool] | None = None,
) -> list[str]:
    """Return the files a gate reviews by default, sorted, only those that exist.

    G1 and G2 review the files the state machine protects from their state on, plus the analysis
    for G1. Later gates review what verify, UAT and operations write to `evidence/`. `exists`
    tells whether a file exists, by default in the working tree.
    """
    found: set[str] = set()
    if gate == "G1":
        found.add(f"{manifest.folder}/analysis.md")
    if gate == "G2":
        for recon in used_recons(project, manifest):
            found.update(path for path in _strings(recon.data) if path.startswith(FIGURES))
    if gate in REVIEWED:
        found.update(
            path for since, path in used_files(project, manifest) if since in REVIEWED[gate]
        )
    else:
        folder = f"{manifest.folder}/evidence/"
        found.update(path for path in project.files if path.startswith(folder))
    present = exists or (lambda path: (project.root / path).is_file())
    return sorted(path for path in found if present(path))


def _strings(data: object) -> Iterator[str]:
    """Yield every text value of a document."""
    if isinstance(data, str):
        yield data
    elif isinstance(data, dict):
        for value in data.values():
            yield from _strings(value)
    elif isinstance(data, list):
        for value in data:
            yield from _strings(value)


def hashes(project: Project, paths: Iterable[str]) -> list[dict[str, str]]:
    """Return `{path, sha256}` of each file, LF line endings for text (as the oracle hash)."""
    return [{"path": path, "sha256": digest(project, path)} for path in sorted(set(paths))]


def digest(project: Project, path: str) -> str:
    """Return the sha256 of a file of the project, or `missing`."""
    return file_digest(project.root / path)
