"""Checks that the oracle of a migration is the one that was approved (SPEC 9, V2)."""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.lint.findings import finding
from harness.core.oracle import oracle_hash, outside_legacy, recorded_hash
from harness.core.project import Artifact, Project
from harness.interfaces import Finding

RULE = "V2/oracle"
HINT = (
    "Restore the protected files and manifest blocks. If the owner approved the change, "
    "a human moves the migration back with `harness state set` and enters the state again."
)


def check_oracle(project: Project, manifest: Artifact) -> Iterator[Finding]:
    """Compare the last recorded `oracle_hash` with the current content."""
    for path, message in outside_legacy(project, manifest):
        yield finding(manifest, path, RULE, message, "The legacy side lives in `legacy/`.")
    recorded = recorded_hash(manifest)
    if recorded is None:
        return
    index, state, value = recorded
    if index is None or value is None:
        message = f"No `oracle_hash` is recorded for state `{state}`."
        where = ("history",) if index is None else ("history", index)
        yield finding(manifest, where, RULE, message, "Only `harness state set` changes a state.")
    elif value != oracle_hash(project, manifest, state):
        message = f"The oracle changed after it was approved in state `{state}`."
        yield finding(manifest, ("history", index, "oracle_hash"), RULE, message, HINT)
