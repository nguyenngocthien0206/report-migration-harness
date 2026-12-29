"""Context: the migrations, and the contracts and products around them."""

from __future__ import annotations

from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.lifecycle import blockers, gate_of, next_state
from harness.core.oracle import find_migration
from harness.core.project import Artifact
from harness.core.verify.scope import current_evidence, migration_files, step_statuses
from harness.errors import ConfigError


@tool()
def list_migrations(call: Call) -> dict[str, Any]:
    """List every migration with its state and the state that comes next."""
    found = [
        {
            "id": str(item.data.get("id")),
            "title": item.data.get("title"),
            "status": item.data.get("status"),
            "next_state": next_state(item),
            "path": item.path,
        }
        for item in call.project.of("manifest")
    ]
    return {"migrations": sorted(found, key=lambda item: str(item["id"]))}


@tool()
def get_migration_context(call: Call, migration: str) -> dict[str, Any]:
    """Return one migration: its manifest, its files, what blocks the next state, its last verify.

    Call this first. `files` groups the paths to read; `verify` is null before the first run.
    """
    manifest = find_migration(call.project, migration)
    target = next_state(manifest)
    return {
        "id": migration,
        "status": manifest.data.get("status"),
        "next_state": target,
        "gate": gate_of(manifest, target) if target else None,
        "blockers": blockers(call.project, manifest, target) if target else [],
        "files": _files(call, manifest),
        "manifest": manifest.data,
        "verify": _verify(call, manifest),
    }


def _files(call: Call, manifest: Artifact) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for path in migration_files(call.project, manifest):
        top = path.split("/")[0]
        if path.startswith(f"{manifest.folder}/"):
            rest = path.removeprefix(f"{manifest.folder}/")
            top = rest.split("/")[0] if "/" in rest else "migration"
        groups.setdefault(top, []).append(path)
    return groups


def _verify(call: Call, manifest: Artifact) -> dict[str, Any] | None:
    evidence, stale = current_evidence(call.project, manifest)
    if evidence is None:
        return {"current": False, "reason": stale} if stale else None
    return {
        "current": stale is None,
        "reason": stale,
        "status": evidence.get("status"),
        "steps": step_statuses(evidence),
    }


@tool()
def get_contract(call: Call, contract: str) -> dict[str, Any]:
    """Return a data contract by id, such as `mart.retail.monthly_net_revenue`.

    It says what every column means, its type, classification and grain. Read it, never guess.
    """
    found = find_one(call, "contract", contract)
    return {"id": contract, "path": found.path, "contract": found.data}


@tool()
def get_product(call: Call, product: str) -> dict[str, Any]:
    """Return a data product by id: its ports, its owner and what it promises."""
    found = find_one(call, "product", product)
    return {"id": product, "path": found.path, "product": found.data}


def find_one(call: Call, kind: str, name: str) -> Artifact:
    """Return an artifact by id, or say which ids are close to it."""
    known = call.project.by_id(kind)
    found = known.get(name)
    if found is None:
        last = name.rpartition(".")[2]
        near = sorted(item for item in known if last and last in item) or sorted(known)
        raise ConfigError(f"There is no {kind} `{name}`. Known: {', '.join(near[:20]) or 'none'}.")
    return found
