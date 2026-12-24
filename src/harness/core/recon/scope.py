"""Which reconciliations belong to a migration."""

from __future__ import annotations

from harness.core.project import Artifact, Project, files_of, texts
from harness.core.recon.metric import metric_refs


def migration_recons(project: Project, manifest: Artifact) -> list[str]:
    """Return the ids of a migration: those of its own specs, and those that it lists."""
    found = set(texts(manifest.data, "reconciliations.*"))
    for path in files_of(manifest.data, "ingestion.*"):
        if name := _id(project, path):
            found.add(f"rec.l0.{name.removeprefix('ing.')}")
    contracts = project.by_id("contract")
    for path in files_of(manifest.data, "transforms.*"):
        name = _id(project, path)
        if name is None:
            continue
        if name.startswith("tr.staging."):
            found.add(f"rec.l1.{name.removeprefix('tr.staging.')}")
        output = project.artifacts[path].data.get("output") or {}
        target = str(output.get("contract"))
        contract = contracts.get(target)
        if contract and target.startswith("mart.") and metric_refs(contract.data):
            found.add(f"rec.l2.{target.removeprefix('mart.')}")
    return sorted(found)


def _id(project: Project, path: str) -> str | None:
    artifact = project.artifacts.get(path)
    name = artifact.data.get("id") if artifact else None
    return name if isinstance(name, str) else None
