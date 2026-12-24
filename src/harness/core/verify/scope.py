"""What a migration verifies: its specs, contracts, SQL, sandbox and the hash of its inputs."""

from __future__ import annotations

import hashlib
import json
import re

from harness.core.artifacts.config import ProjectConfig
from harness.core.oracle import file_digest
from harness.core.project import Artifact, Project, files_of, texts
from harness.core.protection import used_files
from harness.core.refdata.data import refdata_files, refdata_named
from harness.core.transform.graph import build_order
from harness.errors import ConfigError

EVIDENCE = "evidence"
# The steps that must have run and passed for `implemented` (Q-060).
REQUIRED = ("V1", "V2", "V3", "V4", "V5", "V5b", "V6", "V7")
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
    for name in _refdata_read(project, transform_ids(project, manifest)):
        found.update(refdata_files(project, name))
    return sorted(path for path in found if (project.root / path).is_file())


def _refdata_read(project: Project, ids: list[str]) -> list[str]:
    """The reference tables that these transforms read, also through other transforms."""
    try:
        order = build_order(project, ids)
    except ConfigError:
        return []  # a cycle; the build step reports it
    return [name for name in order if refdata_named(project, name) is not None]


def _contract_paths(project: Project, names: list[str]) -> list[str]:
    return [contract.path for name in names for contract in project.named("contract", name)]


# Manifest keys that change with every state step and say nothing about what is verified.
STATE_KEYS = ("status", "history")


def inputs_hash(project: Project, manifest: Artifact) -> str:
    """The hash of the neutral files the migration uses, LF line endings for text.

    Sign-off records are left out, and the manifest counts without `status` and `history`, so
    that requesting a gate or moving a state keeps the evidence current (SPEC 27.2).
    """
    signoffs = f"{manifest.folder}/signoffs/"
    lines = [
        f"{file_digest(project.root / path)}  {path}\n"
        for path in migration_files(project, manifest)
        if path != manifest.path and not path.startswith(signoffs)
    ]
    blocks = {key: value for key, value in manifest.data.items() if key not in STATE_KEYS}
    canonical = json.dumps(
        blocks, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    lines.append(f"{hashlib.sha256(canonical.encode()).hexdigest()}  manifest\n")
    return f"sha256:{hashlib.sha256(''.join(lines).encode()).hexdigest()}"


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
    run = f"Run: harness verify {manifest.data.get('id')}"
    if not isinstance(data, dict):
        return f"`{path}` is no verify evidence. {run}"
    if (data.get("hashes") or {}).get("inputs") != inputs_hash(project, manifest):
        return f"`{path}` was written for other files than the migration has now. {run}"
    # Q-060 (owner, 2026-12-22): "verify ran" means a run in which V1 to V7 and V5b passed.
    statuses = {
        str(step.get("id")): step.get("status")
        for step in data.get("steps") or []
        if isinstance(step, dict)
    }
    missing = [step for step in REQUIRED if statuses.get(step) != "pass"]
    if missing:
        return f"`{path}` does not show {', '.join(missing)} passing. {run} --steps V1-V7"
    return None
