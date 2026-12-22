"""Sign-off records `migrations/<ID>/signoffs/<gate>.yaml`: read, draft and add approvals (27.2)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.governance import Signoff
from harness.core.loading import read_text
from harness.core.project import Artifact, Project
from harness.core.writing import parsed, to_yaml, write_text
from harness.errors import CheckFailedError, ConfigError

HEADER = "written by harness signoff; approvers add to it with `harness signoff record`"


def record_path(manifest: Artifact, gate: str) -> str:
    """Return where the record of a gate lives."""
    return f"{manifest.folder}/signoffs/{gate}.yaml"


def read_record(project: Project, manifest: Artifact, gate: str) -> Signoff | None:
    """Return the record of a gate, None when there is none, or explain why it cannot be read."""
    path = record_path(manifest, gate)
    file = project.root / path
    if not file.is_file():
        return None
    data = parsed(read_text(file))
    try:
        record = Signoff.model_validate(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise CheckFailedError(f"{path}: `{where}` {first['msg']}.") from error
    if record.gate != gate or record.migration != manifest.data.get("id"):
        raise CheckFailedError(f"{path} is the record of another gate or migration.")
    return record


def stamp(now: datetime) -> str:
    """Return a time as the records write it."""
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def draft(manifest: Artifact, gate: str, *, profile: str, now: datetime) -> dict[str, Any]:
    """Return a new record that nobody approved yet."""
    return {
        "gate": gate,
        "migration": manifest.data["id"],
        "governance_profile": profile,
        "break_glass": False,
        "requested_at": stamp(now),
        "review_bundle": f"build/signoff/{manifest.data['id']}/{gate}/",
        "approvals": [],
        "status": "pending",
    }


def write_record(project: Project, path: str, data: dict[str, Any]) -> None:
    """Write a record after checking it against the model."""
    try:
        Signoff.model_validate(data)
    except ValidationError as error:
        raise ConfigError(
            f"{path}: the record would be invalid: {error.errors()[0]['msg']}"
        ) from error
    write_text(project.root / path, to_yaml(data, HEADER))


def as_data(record: Signoff) -> dict[str, Any]:
    """Return a record as plain data, in the order of the model."""
    data: dict[str, Any] = record.model_dump(mode="json", by_alias=True, exclude_none=False)
    for approval in data["approvals"]:
        if approval.get("forge_approval") is None:
            approval.pop("forge_approval", None)
        if approval.get("comment") is None:
            approval.pop("comment", None)
    if data.get("review_bundle") is None:
        data.pop("review_bundle", None)
    return data
