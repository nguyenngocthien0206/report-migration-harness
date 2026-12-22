"""What a migration verifies: its specs, contracts, SQL, sandbox and the hash of its inputs."""

from __future__ import annotations

import hashlib
import json
import re

from harness.core.artifacts.config import ProjectConfig
from harness.core.oracle import file_digest
from harness.core.project import Artifact, Project, files_of, texts
from harness.core.protection import used_files

EVIDENCE = "evidence"
SUMMARY = "summary.json"


def transform_files(project: Project, manifest: Artifact) -> list[str]:
    """The transform specs the manifest lists, in the manifest's order."""
    return [path for path in files_of(manifest.data, "transforms.*") if path in project.artifacts]


def transform_ids(project: Project, manifest: Artifact) -> list[str]:
    """The ids of the transforms of the migration."""
    return [
        str(project.artifacts[path].data.get("id"))
        for path in transform_files(project, manifest)
        if project.artifacts[path].data.get("id")
    ]


def sql_files(project: Project, manifest: Artifact) -> list[str]:
    """The canonical SQL files of the migration's transforms."""
    found: list[str] = []
    for path in transform_files(project, manifest):
        spec = project.artifacts[path]
        found += files_of(spec.data, "sql", spec.folder)
    return found


def ingestion_files(project: Project, manifest: Artifact) -> list[str]:
    """The ingestion specs the manifest lists."""
    return [path for path in files_of(manifest.data, "ingestion.*") if path in project.artifacts]


def migration_files(project: Project, manifest: Artifact) -> list[str]:
    """Every file the migration uses, without its evidence, sorted."""
    found = {path for _, path in used_files(project, manifest)}
    found.add(manifest.path)
    evidence = f"{manifest.folder}/{EVIDENCE}/"
    found.update(
        path
        for path in project.files
        if path.startswith(f"{manifest.folder}/") and not path.startswith(evidence)
    )
    found.update(ingestion_files(project, manifest))
    for path in transform_files(project, manifest):
        found.add(path)
        spec = project.artifacts[path]
        found.update(files_of(spec.data, "sql", spec.folder))
        found.update(_contract_paths(project, texts(spec.data, "output.contract")))
    found.update(_contract_paths(project, texts(manifest.data, "target.contract")))
    return sorted(path for path in found if (project.root / path).is_file())


def _contract_paths(project: Project, names: list[str]) -> list[str]:
    return [contract.path for name in names for contract in project.named("contract", name)]


def inputs_hash(project: Project, manifest: Artifact) -> str:
    """The hash of every file the migration uses, LF line endings for text (as the oracle hash)."""
    listing = "".join(
        f"{file_digest(project.root / path)}  {path}\n"
        for path in migration_files(project, manifest)
    )
    return f"sha256:{hashlib.sha256(listing.encode()).hexdigest()}"


def sandbox_prefix(config: ProjectConfig, migration: str) -> str:
    """The schema prefix of the migration's sandbox: `sbx_ret_001_` for RET-001."""
    id_lower = re.sub(r"[^a-z0-9]+", "_", migration.lower()).strip("_")
    return f"{config.sandbox.pattern.format(id_lower=id_lower)}_"


def verify_ran(project: Project, manifest: Artifact) -> str | None:
    """Return why the migration has no evidence of a verify run on its current files, or None."""
    path = f"{manifest.folder}/{EVIDENCE}/{SUMMARY}"
    file = project.root / path
    if not file.is_file():
        return f"`{path}` is missing. Run: harness verify {manifest.data.get('id')}"
    try:
        data = json.loads(file.read_text("utf-8"))
    except ValueError:
        return f"`{path}` is no JSON. Run: harness verify {manifest.data.get('id')}"
    recorded = (data.get("hashes") or {}).get("inputs") if isinstance(data, dict) else None
    if recorded != inputs_hash(project, manifest):
        return (
            f"`{path}` was written for other files than the migration has now. "
            f"Run: harness verify {manifest.data.get('id')}"
        )
    return None
