"""The append-only audit log (SPEC 26.5): one JSON line per event under `audit.path`."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig

DEFAULT = ".harness/audit"
FILE = "audit.jsonl"


def audit_file(root: Path, config: ProjectConfig | None) -> Path:
    """Return the log file of a project."""
    folder = config.audit.path if config is not None and config.audit is not None else DEFAULT
    return root / folder / FILE


def log_event(
    root: Path, config: ProjectConfig | None, event: str, *, by: str, now: datetime, **details: Any
) -> None:
    """Append one event. The log is never rewritten."""
    path = audit_file(root, config)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": event, "by": by}
    entry.update({key: value for key, value in details.items() if value is not None})
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def read_events(root: Path, config: ProjectConfig | None) -> list[dict[str, Any]]:
    """Return every event, oldest first."""
    path = audit_file(root, config)
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
