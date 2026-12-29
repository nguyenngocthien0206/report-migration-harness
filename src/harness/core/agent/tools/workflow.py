"""Workflow: an agent asks for the next state, and a human decides."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.lifecycle import BLOCKED, blockers, gate_of, next_state
from harness.core.oracle import find_migration
from harness.core.verify.evidence import mask, secret_values
from harness.core.writing import write_text
from harness.errors import ConfigError

FOLDER = ".harness/requests"


@tool(writes=True)
def request_state_change(call: Call, migration: str, to: str, reason: str) -> dict[str, Any]:
    """Ask a human to move a migration to its next state, or to `blocked`. Nothing changes yet.

    Say in `reason` what is done and what you are not sure about. `blockers` lists what is still
    missing; a gate such as G3 is signed by a human.
    """
    manifest = find_migration(call.project, migration)
    status = manifest.data.get("status")
    allowed = [name for name in (next_state(manifest), BLOCKED) if name and name != status]
    if to not in allowed:
        raise ConfigError(
            f"{migration} is `{status}`. You can ask for: {', '.join(allowed) or 'nothing'}."
        )
    if not reason.strip():
        raise ConfigError("Say in `reason` what is done, so that a human can decide.")
    now = datetime.now(UTC)
    path = f"{FOLDER}/{now:%Y%m%dT%H%M%S%f}-{migration}-{to}.json"
    gate = gate_of(manifest, to)
    request: dict[str, Any] = {
        "migration": migration,
        "from": status,
        "to": to,
        "gate": gate,
        "reason": reason.strip(),
        "blockers": [] if to == BLOCKED else blockers(call.project, manifest, to),
        "requested_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "requested_by": "agent:mcp",
    }
    request = mask(request, secret_values(call.config, call.environ))  # the file is kept
    write_text(call.root / path, json.dumps(request, indent=2, ensure_ascii=False) + "\n")
    return {
        **request,
        "request": path,
        "status": "requested",
        "command": f"harness state set {migration} {to}",
    }
