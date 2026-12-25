"""V4: every table behind the legacy object reaches the migration (SPEC 11, 6.1, Q-120).

A table is covered in one of three ways:
- an ingestion spec of the migration loads it
- `legacy.upstream` names the ETL procedure that fills it with `decision: transform`, and the
  migration lists the transform of `target_ref`; then what the procedure reads has to be covered
- `legacy.upstream` names the table itself, and a transform of the migration reads the reference
  data contract of `target_ref`
"""

from __future__ import annotations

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
    procedures = _procedures(project, manifest)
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
        fillers = [entry for entry in procedures if name in _names(entry, "writes")]
        for entry in fillers:
            waiting += [(str(read), f"`{entry['object']}`") for read in entry.get("reads") or []]
        if not fillers:
            found.append(_missing(table, reader, manifest))
    return found


def _names(entry: Mapping[str, Any], key: str) -> set[str]:
    return {str(name).lower() for name in entry.get(key) or []}


def _loaded(project: Project, manifest: Artifact) -> set[str]:
    """`schema.table` of every ingestion spec of the migration."""
    found = set()
    for path in ingestion_files(project, manifest):
        obj = (project.artifacts[path].data.get("source") or {}).get("object") or {}
        if obj.get("table"):
            found.add(f"{obj.get('schema', '')}.{obj['table']}".lower())
    return found


def _transforms(project: Project, manifest: Artifact) -> list[Mapping[str, Any]]:
    paths = files_of(manifest.data, "transforms.*")
    return [project.artifacts[path].data for path in paths if path in project.artifacts]


def _upstream(manifest: Artifact) -> list[Mapping[str, Any]]:
    legacy = manifest.data.get("legacy") or {}
    return [entry for entry in legacy.get("upstream") or [] if entry.get("target_ref")]


def _replaced(project: Project, manifest: Artifact) -> set[str]:
    """Legacy tables whose reference data a transform of the migration reads."""
    read = {
        str(contract)
        for spec in _transforms(project, manifest)
        for contract in (spec.get("inputs") or {}).values()
        if str(contract).startswith(REFERENCE)
    }
    return {str(e["object"]).lower() for e in _upstream(manifest) if e["target_ref"] in read}


def _procedures(project: Project, manifest: Artifact) -> list[Mapping[str, Any]]:
    """Inventory entries of the ETL procedures that a transform of the migration replaces."""
    listed = {str(spec.get("id")) for spec in _transforms(project, manifest)}
    absorbed = {
        str(entry["object"]).lower()
        for entry in _upstream(manifest)
        if entry.get("decision") == "transform" and entry["target_ref"] in listed
    }
    return [
        entry
        for inventory in project.of("inventory")
        for entry in inventory.data.get("objects") or []
        if str(entry.get("object")).lower() in absorbed
    ]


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
