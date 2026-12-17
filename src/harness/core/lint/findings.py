"""Builds findings of one artifact with a clickable location."""

from __future__ import annotations

from harness.core.loading import DataPath
from harness.core.project import Artifact
from harness.interfaces import Finding

# Rules of the SPEC that say "this artifact is valid". Other kinds use V2/schema.
SCHEMA_RULES = {
    "contract": "CON-001",
    "ingest": "ING-001",
    "pack": "PCK-001",
    "product": "PRD-001",
    "signoff": "SGN-001",
    "transform": "TRF-001",
}


def schema_rule(kind: str) -> str:
    """Return the rule id of a schema failure."""
    return SCHEMA_RULES.get(kind, "V2/schema")


def show_path(path: DataPath) -> str:
    """Write a data path as text, such as `nodes[2].ref`."""
    text = ""
    for part in path:
        text += f"[{part}]" if isinstance(part, int) else f".{part}" if text else part
    return text


def finding(artifact: Artifact, path: DataPath, rule: str, message: str, hint: str = "") -> Finding:
    """Return an error at one value of an artifact."""
    line = artifact.document.line(path) if artifact.document else None
    return at_line(artifact.path, line, rule, message, hint)


def at_line(path: str, line: int | None, rule: str, message: str, hint: str = "") -> Finding:
    """Return an error at one line of a file."""
    location = f"{path}:{line}" if line else path
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=location)
