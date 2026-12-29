"""What a gate reviews: the evidence files of a sign-off and their hashes (SPEC 27.1, 27.2)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator

from harness.core.loading import DocumentError, decode
from harness.core.oracle import file_digest, text_digest
from harness.core.project import Artifact, Project
from harness.core.protection import used_files, used_recons

FIGURES = "reconciliations/control_figures/"
ANALYSIS = "analysis.md"
LOG = "## Parity diagnosis log"
# What would start a new section of the document: `# x`, `## x`, or a line of `===` or `---`.
SECTION = re.compile(r" {0,3}(#{1,2}(\s|$)|(=+|-+)\s*$)")
# Raw HTML, or the target of a link such as `[proof]: ...`, can change how the text above reads.
# Both also work inside a quote, a list or a line of text.
REACHING = re.compile(r"<[a-z!/?]|\]:", re.IGNORECASE)

GATE_STATE = {
    "G1": "analyzed",
    "G2": "specified",
    "G3": "verified",
    "G4": "approved",
    "G5": "cut_over",
    "G6": "retired",
}
# Where the later gates find their own evidence, so that new evidence of one gate leaves the
# records of the others valid. G3 reviews what verify wrote (`_verify_evidence`).
SUBFOLDERS = {"G4": "uat", "G5": "shadow", "G6": "decommission"}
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
    for G1. G3 reviews `evidence/summary.json` and the files its steps list; G4, G5 and G6 review
    `evidence/uat/`, `evidence/shadow/` and `evidence/decommission/`. `exists` tells whether a
    file exists, by default in the working tree.
    """
    found: set[str] = set()
    if gate == "G1":
        found.add(f"{manifest.folder}/{ANALYSIS}")
    if gate == "G2":
        for recon in used_recons(project, manifest):
            found.update(path for path in _strings(recon.data) if path.startswith(FIGURES))
    if gate in REVIEWED:
        found.update(
            path for since, path in used_files(project, manifest) if since in REVIEWED[gate]
        )
    elif gate == "G3":
        found.update(_verify_evidence(project, manifest))
    elif gate in SUBFOLDERS:
        folder = f"{manifest.folder}/evidence/{SUBFOLDERS[gate]}/"
        found.update(path for path in project.files if path.startswith(folder))
    present = exists or (lambda path: (project.root / path).is_file())
    return sorted(path for path in found if present(path))


def _verify_evidence(project: Project, manifest: Artifact) -> Iterator[str]:
    """`summary.json` of the last verify run and the files its steps name (SPEC 5.10)."""
    summary = f"{manifest.folder}/evidence/summary.json"
    yield summary
    # The project's own copy: at an older commit it is the summary that the review saw (Q-047).
    artifact = project.artifacts.get(summary)
    data = artifact.data if artifact is not None else None
    for step in data.get("steps") or [] if isinstance(data, dict) else []:
        for name in (step or {}).get("artifacts") or []:
            if isinstance(name, str) and name.startswith("evidence/"):
                yield f"{manifest.folder}/{name}"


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


def still_approved(project: Project, path: str, sha256: str) -> bool:
    """Tell whether a file is what was approved.

    The diagnosis log of an analysis is written after G1, so it may grow (Q-143): the file still
    counts when it is the approved text with lines added at the end of that log, its last section.
    """
    if digest(project, path) == sha256:
        return True
    if not (path.startswith("migrations/") and path.endswith(f"/{ANALYSIS}")):
        return False
    try:
        text = decode((project.root / path).read_bytes())
    except (OSError, DocumentError):
        return False
    lines = text.splitlines(keepends=True)
    sections = [number for number, line in enumerate(lines) if SECTION.match(line)]
    if not sections or lines[sections[-1]].strip() != LOG:
        return False
    for end in range(sections[-1] + 1, len(lines)):
        approved = "".join(lines[:end])
        if sha256 in (text_digest(approved), text_digest(approved.removesuffix("\n"))):
            return not any(REACHING.search(line) for line in lines[end:])
    return False
