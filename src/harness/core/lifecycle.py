"""The migration state machine (SPEC 9). Only `set_state` changes the state of a migration."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args

from harness.core.artifacts.migration import STATES, State
from harness.core.lint import check_artifact
from harness.core.loading import DocumentError, parse_yaml
from harness.core.oracle import (
    RECORDED_IN,
    find_migration,
    oracle_hash,
    outside_legacy,
    recorded_hash,
)
from harness.core.project import Artifact, Project, find, texts
from harness.core.protection import main_state, reached
from harness.errors import CheckFailedError, ConfigError

# Tells why a gate is closed, or None when a valid sign-off opens it.
type GateCheck = Callable[[Project, Artifact, str], str | None]

BLOCKED, DROPPED = "blocked", "retire_without_migration"
FINAL = ("retired", DROPPED)
GATES = {
    "analyzed": "G1",
    "ingestion_ready": "G2",
    "specified": "G2",
    "verified": "G3",
    "approved": "G4",
    "cut_over": "G5",
    "retired": "G6",
    DROPPED: "G6",
}
# Criteria of SPEC 9 that nothing can check yet -> the problems that add the check.
PENDING = {
    "ingestion_ready": ("ingestion conformance and the L0/L1 reconciliation", "`reconciliation`"),
    "implemented": ("that verify ran", "`verify-pipeline`"),
    "verified": ("that verify is green", "`verify-pipeline`"),
    "uat": ("the promotion to `uat`", "`uat-and-environments`"),
    "approved": ("that the business reviewed the UAT cases", "`uat-and-environments`"),
    "shadow": ("the promotion to `prod`", "`uat-and-environments`"),
    "cut_over": ("the cutover and the consumer notice", "`operations`"),
    "retired": ("the decommission checklist", "`operations`"),
}


def closed_gate(project: Project, manifest: Artifact, gate: str) -> str | None:
    """Refuse every gate: nothing can check a sign-off record yet."""
    return f"Gate {gate} needs a sign-off, which cannot be checked until `signoff` is solved."


def is_agent(who: str) -> bool:
    """Tell whether a principal is an agent."""
    return who.startswith("agent:")


def next_state(manifest: Artifact) -> str | None:
    """Return the state that normally comes next."""
    status, current = manifest.data.get("status"), main_state(manifest.data)
    if status in FINAL or current is None:
        return None
    return current if status == BLOCKED else STATES[STATES.index(current) + 1]


def gate_of(manifest: Artifact, to: str) -> str | None:
    """Return the gate in front of a state. Going on after a block needs no new sign-off."""
    current = main_state(manifest.data)
    if to in STATES and current in STATES and reached(current, to):
        return None
    return GATES.get(to)


def blockers(
    project: Project, manifest: Artifact, to: str, gates: GateCheck = closed_gate
) -> list[str]:
    """Return every reason why the migration cannot enter the state that comes next."""
    if manifest.data.get("status") == BLOCKED and to != DROPPED:
        return []
    found = list(_unmet(project, manifest, to))
    if to in PENDING:
        what, owner = PENDING[to]
        found.append(f"The harness cannot check {what} until {owner} is solved.")
    gate = gate_of(manifest, to)
    reason = gates(project, manifest, gate) if gate else None
    return [*found, reason] if reason else found


def _unmet(project: Project, manifest: Artifact, to: str) -> Iterator[str]:
    """Check the entry criteria that depend on files."""
    approved = recorded_hash(manifest)
    if (
        to in STATES
        and approved
        and approved.value != oracle_hash(project, manifest, approved.state)
    ):
        yield f"The oracle is not the one approved for `{approved.state}`. Restore it first."
    if to == "extracted":
        bundles = [f"{manifest.folder}/{name}" for name in texts(manifest.data, "legacy.bundle")]
        yield from _valid(project, bundles, "legacy bundle")
    elif to == "analyzed":
        analysis = project.root / manifest.folder / "analysis.md"
        if not analysis.is_file() or not analysis.read_bytes().strip():
            yield f"`{manifest.folder}/analysis.md` is missing or empty."
        yield from _valid(project, _contracts(project, manifest, "legacy"), "legacy contract")
        yield from (reason for _, reason in outside_legacy(project, manifest))
    elif to == "specified":
        yield from _valid(project, _contracts(project, manifest, "target"), "target contract")
        for block in ("parity", "reconciliations"):
            if not any(value for _, value in find(manifest.data, block)):
                yield f"The manifest has no `{block}`."


def _contracts(project: Project, manifest: Artifact, side: str) -> list[str]:
    names = texts(manifest.data, f"{side}.contract")
    return [contract.path for name in names for contract in project.named("contract", name)]


def _valid(project: Project, paths: list[str], what: str) -> Iterator[str]:
    """Yield a reason when the artifact is missing or does not pass lint."""
    artifacts = [project.artifacts[path] for path in paths if path in project.artifacts]
    if not artifacts:
        yield f"The {what} does not exist."
    for artifact in artifacts:
        for found in check_artifact(project, artifact):
            if found.severity == "error":
                yield f"{found.location}: {found.message}"


def set_state(
    root: Path,
    migration: str,
    to: str,
    *,
    by: str,
    note: str | None,
    now: datetime,
    gates: GateCheck | None = None,
) -> str:
    """Move a migration to another state, write it to the manifest and return the old state."""
    project = Project.load(Path(os.path.realpath(root)))
    manifest = find_migration(project, migration)
    if to not in get_args(State.__value__):
        raise ConfigError(
            f"There is no state `{to}`. States: {', '.join(get_args(State.__value__))}."
        )
    by, note = by.strip(), (note or "").strip()
    if not by:
        raise ConfigError("Nobody is named. Add --by with the person who changes the state.")
    status = _checked_status(manifest)
    _check_move(project, manifest, to, by, note, gates or closed_gate)
    entry: dict[str, Any] = {"from": status, "to": to}
    entry["at"] = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry["by"] = by
    if to in RECORDED_IN and not _was_in(manifest, to):
        entry["oracle_hash"] = oracle_hash(project, manifest, to)
    if note:
        entry["note"] = note
    _write(project.root / manifest.path, manifest, entry)
    return status


def _was_in(manifest: Artifact, to: str) -> bool:
    """Tell whether the migration is at or after a state already."""
    current = main_state(manifest.data)
    return current is not None and reached(current, to)


def _checked_status(manifest: Artifact) -> str:
    status, history = manifest.data.get("status"), texts(manifest.data, "history.*.to")
    if not isinstance(status, str) or not history or history[-1] != status:
        raise CheckFailedError(
            f"{manifest.path}: `status` and the last entry of `history` disagree. "
            "Restore both from Git: only `harness state set` changes them."
        )
    return status


def _check_move(
    project: Project, manifest: Artifact, to: str, by: str, note: str, gates: GateCheck
) -> None:
    """Raise when the transition is not allowed."""
    status, current = manifest.data["status"], main_state(manifest.data)
    if current is None:
        raise CheckFailedError(f"{manifest.path}: the history names no state before `{status}`.")
    if to == status:
        raise CheckFailedError(f"The migration is already in state `{to}`.")
    if status in FINAL:
        raise CheckFailedError(f"`{status}` is final.")
    if not note and to == BLOCKED:
        raise CheckFailedError("Blocking a migration needs a reason. Add --note.")
    if to == BLOCKED:
        return
    if to in STATES and reached(current, to) and to != current:
        if is_agent(by):
            raise CheckFailedError("Only a human moves a migration back.")
        if not note:
            raise CheckFailedError("Moving back needs a reason. Add --note.")
        return
    expected = next_state(manifest)
    if to not in (expected, DROPPED):
        raise CheckFailedError(f"From `{status}` the next state is `{expected}`, not `{to}`.")
    gate = GATES.get(to)  # also after a block, where a human needs no new sign-off
    if gate and is_agent(by):
        raise CheckFailedError(f"State `{to}` is behind gate {gate}. An agent never passes a gate.")
    reasons = blockers(project, manifest, to, gates)
    if reasons:
        raise CheckFailedError(f"The migration cannot enter `{to}`:\n- " + "\n- ".join(reasons))


# Writing


def _write(path: Path, manifest: Artifact, entry: dict[str, Any]) -> None:
    """Change two places of the text, so that comments and layout stay as they are."""
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    document = manifest.document
    last = len(manifest.data["history"]) - 1
    status_line, item_line = (
        (document.line(("status",)), document.line(("history", last))) if document else (None, None)
    )
    changed = None
    if status_line and item_line:
        status = re.compile(r"^(status:\s*)([\"']?)[a-z_]+\2")
        lines[status_line - 1] = status.sub(
            rf"\g<1>\g<2>{entry['to']}\g<2>", lines[status_line - 1]
        )
        dash = re.match(r"^(\s*)-\s", lines[item_line - 1])
        if dash:
            end = _end_of_item(lines, item_line, len(dash[1]))
            if not lines[end - 1].endswith("\n"):
                lines[end - 1] += newline
            lines.insert(end, f"{dash[1]}- {_flow(entry)}{newline}")
            changed = "".join(lines)
    expected = {
        **manifest.data,
        "status": entry["to"],
        "history": [*manifest.data["history"], entry],
    }
    if changed is None or _parsed(changed) != expected:
        raise CheckFailedError(
            f"{manifest.path}: cannot add a line to `history`. Write it as a list with one `- ` "
            "entry per state."
        )
    _replace(path, changed.encode("utf-8"))


def _end_of_item(lines: list[str], start: int, indent: int) -> int:
    """Return the number of the last line that belongs to a list item."""
    end = start
    for number in range(start, len(lines)):
        line = lines[number]
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        if line.strip() and not line.lstrip().startswith("#"):
            end = number + 1
    return end


def _flow(entry: dict[str, Any]) -> str:
    """Write one history entry. JSON text is valid YAML."""
    plain = ("from", "to")
    parts = [
        f"{key}: {value if key in plain else json.dumps(value, ensure_ascii=False)}"
        for key, value in entry.items()
    ]
    return "{" + ", ".join(parts) + "}"


def _parsed(text: str) -> Any:
    try:
        return parse_yaml(text.replace("\r\n", "\n")).data
    except DocumentError:
        return None


def _replace(path: Path, content: bytes) -> None:
    """Write the whole file or nothing."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(content)
    temporary = Path(file.name)
    temporary.chmod(path.stat().st_mode)
    temporary.replace(path)
