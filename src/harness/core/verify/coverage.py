"""V4: every table behind the legacy object reaches the migration (SPEC 11, 6.1, Q-120).

A table is covered in one of four ways:
- an ingestion spec of the migration loads it
- `legacy.upstream` names it with `decision: ingest_output`, and the migration lists the ingestion
  spec of `target_ref`, which loads the same data from files or an API and fills no other table
  (Q-124)
- `legacy.upstream` names every procedure that fills it with `decision: transform`, and the
  migration lists the transform of each `target_ref`; then what they read has to be covered, and the
  inventory has to know what that is
- `legacy.upstream` names the table itself, and a transform of the migration reads the reference
  data contract of `target_ref`
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from harness.core.project import Artifact, Project, files_of
from harness.core.verify.scope import ingestion_files
from harness.interfaces import Finding

RULE = "V4/coverage"
REFERENCE = "ref."  # ids of reference data contracts


def coverage(project: Project, manifest: Artifact) -> list[Finding]:
    """Return a finding for every table that nothing covers."""
    bundles = files_of(manifest.data, "legacy.bundle", manifest.folder)
    bundle = project.artifacts.get(bundles[0]) if bundles else None
    if bundle is None:
        return []
    loaded = _loaded(project, manifest)
    replaced = _replaced(project, manifest)
    absorbed = _absorbed(project, manifest)
    found = []
    waiting = [(str(t), "The legacy object") for t in (bundle.data.get("lineage") or {})["reads"]]
    seen: set[str] = set()
    while waiting:
        table, reader = waiting.pop(0)
        if (name := table.lower()) in seen:
            continue
        seen.add(name)
        if ".".join(name.split(".")[-2:]) in loaded or name in replaced:
            continue
        writers = [entry for entry in _objects(project) if name in _names(entry, "writes")]
        if not writers or not {str(entry.get("object")).lower() for entry in writers} <= absorbed:
            found.append(_missing(table, reader, manifest))
            continue
        for entry in writers:
            waiting += [(str(read), f"`{entry['object']}`") for read in entry.get("reads") or []]
            if not _known(entry):
                found.append(_unknown(entry, manifest))
    return found


def _names(entry: Mapping[str, Any], key: str) -> set[str]:
    return {str(name).lower() for name in entry.get(key) or []}


def _loaded(project: Project, manifest: Artifact) -> set[str]:
    """`schema.table` of every ingestion spec of the migration."""
    found = set()
    for spec in _ingestion(project, manifest):
        obj = (spec.get("source") or {}).get("object") or {}
        if obj.get("table"):
            found.add(f"{obj.get('schema', '')}.{obj['table']}".lower())
    return found


def _ingestion(project: Project, manifest: Artifact) -> list[Mapping[str, Any]]:
    return [project.artifacts[path].data for path in ingestion_files(project, manifest)]


def _transforms(project: Project, manifest: Artifact) -> list[Mapping[str, Any]]:
    paths = files_of(manifest.data, "transforms.*")
    return [project.artifacts[path].data for path in paths if path in project.artifacts]


def _upstream(manifest: Artifact) -> list[Mapping[str, Any]]:
    legacy = manifest.data.get("legacy") or {}
    return [entry for entry in legacy.get("upstream") or [] if entry.get("target_ref")]


def _replaced(project: Project, manifest: Artifact) -> set[str]:
    """Legacy tables that the reference data of a transform or a load of files or an API replaces.

    A spec that reads a database names its own table, and one spec fills one table (Q-124).
    """
    filled = Counter(
        str(entry["target_ref"])
        for entry in _upstream(manifest)
        if entry.get("decision") == "ingest_output"
    )
    listed = {
        name
        for spec in _ingestion(project, manifest)
        if not ((spec.get("source") or {}).get("object") or {}).get("table")
        and filled[name := str(spec.get("id"))] == 1
    }
    read = {
        str(contract)
        for spec in _transforms(project, manifest)
        for contract in (spec.get("inputs") or {}).values()
        if str(contract).startswith(REFERENCE)
    }
    return {
        str(entry["object"]).lower()
        for entry in _upstream(manifest)
        if entry["target_ref"] in read
        or (entry.get("decision") == "ingest_output" and entry["target_ref"] in listed)
    }


def _absorbed(project: Project, manifest: Artifact) -> set[str]:
    """The ETL procedures that a transform of the migration replaces."""
    listed = {str(spec.get("id")) for spec in _transforms(project, manifest)}
    return {
        str(entry["object"]).lower()
        for entry in _upstream(manifest)
        if entry.get("decision") == "transform" and entry["target_ref"] in listed
    }


def _objects(project: Project) -> list[Mapping[str, Any]]:
    """Every object of the inventory."""
    return [
        entry
        for inventory in project.of("inventory")
        for entry in inventory.data.get("objects") or []
    ]


def _known(entry: Mapping[str, Any]) -> bool:
    """The scan read the whole procedure and found a source outside the tables it writes."""
    outside = _names(entry, "reads") - _names(entry, "writes")
    return entry.get("parse_status") == "complete" and bool(outside)


def _unknown(entry: Mapping[str, Any], manifest: Artifact) -> Finding:
    return Finding(
        rule=RULE,
        severity="error",
        message=f"The inventory does not say where `{entry['object']}` gets its rows from: its "
        f"parse status is `{entry.get('parse_status')}`, and it reads "
        f"{', '.join(map(str, entry.get('reads') or [])) or 'nothing'}.",
        hint="Load its output with an ingestion spec (`ingest_output`), or scan it completely.",
        location=manifest.path,
    )


def _missing(table: str, reader: str, manifest: Artifact) -> Finding:
    return Finding(
        rule=RULE,
        severity="error",
        message=f"{reader} reads {table}, which no ingestion spec of the migration loads.",
        hint=(
            "Write an ingestion spec for it and list it under `ingestion`. When a transform or "
            "reference data replaces it, name it in `legacy.upstream` with its `target_ref`."
        ),
        location=manifest.path,
    )
