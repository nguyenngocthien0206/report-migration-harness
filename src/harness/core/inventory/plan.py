"""The migration plan: ranked by the harness, completed by people (SPEC 6.1)."""

from __future__ import annotations

import json
from collections.abc import Collection
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.inventory import Inventory, Plan
from harness.core.artifacts.migration import STATES
from harness.core.inventory.classify import exports_of
from harness.core.loading import load_document
from harness.core.project import Project
from harness.core.writing import to_yaml, write_text
from harness.errors import CheckFailedError, ConfigError

FIRST_STATE = STATES[0]
INVENTORY, PLAN = "inventory/inventory.yaml", "inventory/plan.yaml"
HEADER = "written by harness inventory plan; complete the empty fields, a later run keeps them"
PEOPLE = ("title", "pack", "owner", "reviewers", "priority", "regulatory")
KEPT = ("id", "system", *PEOPLE)
WEIGHTS = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 2}

type Entry = dict[str, Any]


def _read(root: Path, path: str, model: type[Inventory] | type[Plan]) -> dict[str, Any]:
    """Return a file that fits its model."""
    data = load_document(root / path).data
    try:
        model.model_validate_json(json.dumps(data), strict=True)
    except ValidationError as error:
        first = error.errors(include_url=False)[0]
        where = ".".join(map(str, first["loc"]))
        raise ConfigError(f"{path}: `{where}`: {first['msg']}. Run: harness lint") from error
    return dict(data)


def read_inventory(root: Path) -> dict[str, Any]:
    """Return `inventory/inventory.yaml`."""
    if not (root / INVENTORY).is_file():
        raise ConfigError(f"{INVENTORY} does not exist. Run: harness inventory scan")
    return _read(root, INVENTORY, Inventory)


def scanned_workbooks(root: Path) -> list[dict[str, Any]] | None:
    """Return the workbooks of the inventory; None without an inventory or a workbook scan.

    An inventory that does not fit its model still fails.
    """
    if not (root / INVENTORY).is_file():
        return None
    found = read_inventory(root).get("workbooks")
    return found if isinstance(found, list) else None


def read_plan(root: Path) -> dict[str, Any]:
    """Return `inventory/plan.yaml`, or an empty plan."""
    if not (root / PLAN).is_file():
        return {"overrides": [], "migrations": [], "not_migrated": []}
    return _read(root, PLAN, Plan)


def read_overrides(root: Path) -> frozenset[str]:
    """Return the objects that people declared to be exports."""
    return exports_of(read_plan(root))


def migrations_of(project: Project) -> dict[tuple[str, Any], str]:
    """Return the id of the migration of each object and dataset.

    A manifest that cannot be read is an error: its migration would look as if it did not exist.
    """
    found = {}
    for manifest in project.of("manifest"):
        if not isinstance(manifest.data.get("id"), str):
            raise CheckFailedError(
                f"{manifest.path} cannot be read, so nobody knows which object it migrates. "
                "Run: harness lint"
            )
        legacy = manifest.data.get("legacy")
        name = manifest.data.get("id")
        if isinstance(legacy, dict) and isinstance(name, str):
            found[(str(legacy.get("object")).lower(), legacy.get("dataset"))] = name
    return found


def make_plan(
    project: Project, inventory: dict[str, Any], known: dict[str, Any], systems: Collection[str]
) -> dict[str, Any]:
    """Return the plan of the inventory. What people wrote into the known plan stays."""
    exports = {name.lower() for name in exports_of(known)}
    before = {
        (item["object"].lower(), item["dataset"]): item
        for item in (*known.get("parked", ()), *known["migrations"])
    }
    existing = migrations_of(project)
    objects = {item["object"]: item for item in inventory["objects"]}
    entries: list[Entry] = []
    others: list[Entry] = []
    for item in inventory["objects"]:
        name = item["object"]
        if item["recommendation"] != "migrate" and name.lower() not in exports:
            others.append({key: item[key] for key in ("object", "recommendation", "reason")})
            continue
        for dataset in range(max(1, item["result_sets"])):
            old = before.pop((name.lower(), dataset), {})
            entry = _entry(item, dataset, old, systems)
            entry["upstream"] = _support(item, objects)
            entry["id"] = entry["id"] or existing.get((name.lower(), dataset))
            entries.append(entry)
    entries.sort(key=lambda entry: (-entry["score"], entry["object"], entry["dataset"]))
    for rank, entry in enumerate(entries, 1):
        entry["rank"] = rank
    # What people wrote for an object that is gone or needs no migration now, may be needed again.
    parked = [
        {key: item.get(key) for key in ("object", "dataset", *KEPT)}
        for _, item in sorted(before.items())
        if any(item.get(key) not in (None, "", []) for key in PEOPLE)
    ]
    used = {*project.ids("manifest"), *(item["id"] for item in parked if item["id"])}
    _number(entries, used, prefixes_of(project))
    plan = {"overrides": known["overrides"], "migrations": entries, "not_migrated": others}
    return {**plan, "parked": parked} if parked else plan


def _support(item: Entry, objects: dict[str, Entry]) -> list[str]:
    """Return the ETL procedures of the chain and the helper objects (SPEC 5.3), ETL first."""
    helpers: set[str] = set()
    level = {item["object"], *item["upstream_chain"]}
    while level:
        used = {name for one in level if one in objects for name in objects[one]["depends_on"]}
        level = {n for n in used if n in objects and objects[n]["role"] == "helper"} - helpers
        helpers |= level
    return [*item["upstream_chain"], *sorted(helpers - {*item["upstream_chain"]})]


def _entry(item: Entry, dataset: int, old: Entry, systems: Collection[str]) -> Entry:
    complexity = item["complexity"]["score"]
    weight = WEIGHTS[old.get("priority")]
    database = item["object"].partition(".")[0].lower()
    entry: Entry = {
        "object": item["object"],
        "dataset": dataset,
        "rank": 1,
        "score": round((item["executions_180d"] or 0) * weight / complexity, 2),
        "executions_180d": item["executions_180d"],
        "complexity": complexity,
        "upstream": [],
    }
    entry |= {key: old.get(key) for key in KEPT}
    # The connection with the name of the database, unless a person names another one.
    entry["system"] = entry["system"] or next((n for n in systems if n.lower() == database), None)
    return entry


def prefixes_of(project: Project) -> dict[str, str]:
    """Return the `id_prefix` of every pack that declares one (D-053)."""
    return {
        str(pack.data.get("name")): prefix
        for pack in project.of("pack")
        if isinstance(prefix := pack.data.get("id_prefix"), str)
    }


def _number(entries: list[Entry], used: Collection[str], prefixes: dict[str, str]) -> None:
    """Give the next free id of its pack to every entry that has a pack and no id."""
    taken = {*used, *(entry["id"] for entry in entries if entry["id"])}
    for entry in entries:
        prefix = prefixes.get(entry["pack"] or "")
        if entry["id"] or prefix is None:
            continue
        number = 1
        while f"{prefix}-{number:03}" in taken:
            number += 1
        entry["id"] = f"{prefix}-{number:03}"
        taken.add(entry["id"])


def write_plan(root: Path, plan: dict[str, Any]) -> bool:
    """Write `inventory/plan.yaml`. Return whether it changed."""
    return write_text(root / PLAN, to_yaml(plan, HEADER))


def add_override(
    known: dict[str, Any], inventory: dict[str, Any], name: str, *, by: str, reason: str
) -> dict[str, Any]:
    """Return the plan with one more object that counts as an export."""
    if not reason.strip():
        raise CheckFailedError("Treating an object as an export needs a reason. Add --note.")
    if by.startswith("agent:"):
        raise CheckFailedError("Only a human decides that an object is an export.")
    found = next(
        (item["object"] for item in inventory["objects"] if item["object"].lower() == name.lower()),
        None,
    )
    if found is None:
        raise ConfigError(f"{INVENTORY} has no object `{name}`.")
    entry = {"object": found, "role": "export", "by": by, "reason": reason.strip()}
    others = [item for item in known["overrides"] if item["object"] != found]
    overrides = sorted([*others, entry], key=lambda item: str(item["object"]))
    return {**known, "overrides": overrides}


def missing_in(entry: Entry) -> list[str]:
    """Return the fields that a person still has to fill before a migration can be created."""
    names = ("id", "system", *PEOPLE)
    return [name for name in names if entry[name] is None or entry[name] in ("", [])]
