"""What a migration verifies: its specs, contracts, SQL, sandbox and the hash of its inputs."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.git import has_local_changes, show_file
from harness.core.oracle import content_digest, file_digest
from harness.core.project import Artifact, Project, files_of, texts
from harness.core.protection import used_files
from harness.core.recon.scope import migration_recons
from harness.core.refdata.data import refdata_files, refdata_named
from harness.core.transform.graph import build_order
from harness.core.verify.steps import ORDER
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
    found.update(_report_files(project, manifest))
    for path in transform_files(project, manifest):
        found.add(path)
        spec = project.artifacts[path]
        found.update(files_of(spec.data, "sql", spec.folder))
        found.update(_contract_paths(project, texts(spec.data, "output.contract")))
    found.update(_contract_paths(project, texts(manifest.data, "target.contract")))
    found.update(_recon_files(project, manifest))
    for name in _refdata_read(project, transform_ids(project, manifest)):
        found.update(refdata_files(project, name))
    return sorted(path for path in found if (project.root / path).is_file())


def _report_files(project: Project, manifest: Artifact) -> Iterator[str]:
    """The report specs that V14 checks, and the workbooks it compares them with."""
    yield from (path for path in files_of(manifest.data, "reports.*") if path in project.artifacts)
    yield from texts(manifest.data, "report_parity.*.workbook")


def _recon_files(project: Project, manifest: Artifact) -> Iterator[str]:
    """The hand-written recons that V13 runs, listed or not, and their control figures."""
    for name in migration_recons(project, manifest):
        for recon in project.named("recon", name):
            yield recon.path
            refs = [*texts(recon.data, "left.ref"), *texts(recon.data, "right.ref")]
            yield from (ref for ref in refs if ref in project.artifacts)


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


def current_evidence(
    project: Project, manifest: Artifact
) -> tuple[dict[str, Any] | None, str | None]:
    """Return the evidence of the last verify run, or why it says nothing about the files now."""
    path = f"{manifest.folder}/{EVIDENCE}/{SUMMARY}"
    file = project.root / path
    run = f"Run: harness verify {manifest.data.get('id')}"
    if not file.is_file():
        return None, f"`{path}` is missing. {run}"
    try:
        data = json.loads(file.read_text("utf-8"))
    except ValueError:
        return None, f"`{path}` is no JSON. {run}"
    if not isinstance(data, dict):
        return None, f"`{path}` is no verify evidence. {run}"
    if (data.get("hashes") or {}).get("inputs") != inputs_hash(project, manifest):
        return None, f"`{path}` was written for other files than the migration has now. {run}"
    return data, None


def step_statuses(data: dict[str, Any]) -> dict[str, Any]:
    """Return the status of every step in the evidence."""
    return {
        str(step.get("id")): step.get("status")
        for step in data.get("steps") or []
        if isinstance(step, dict)
    }


def verify_ran(project: Project, manifest: Artifact) -> str | None:
    """Return why the migration has no evidence of a verify run on its current files, or None."""
    data, reason = current_evidence(project, manifest)
    if data is None:
        return reason
    # Q-060 (owner, 2026-12-22): "verify ran" means a run in which V1 to V7 and V5b passed.
    statuses = step_statuses(data)
    missing = [step for step in REQUIRED if statuses.get(step) != "pass"]
    if missing:
        path = f"{manifest.folder}/{EVIDENCE}/{SUMMARY}"
        run = f"Run: harness verify {manifest.data.get('id')} --steps V1-V7"
        return f"`{path}` does not show {', '.join(missing)} passing. {run}"
    return None


def verify_green(project: Project, manifest: Artifact) -> Iterator[str]:
    """Yield every reason why the evidence does not open `verified` (SPEC 9).

    Every step passed on the current files, V5b compared two transform bindings, and the evidence
    and every file that it stands for are committed, so that G3 reviews what is in Git.
    """
    data, reason = current_evidence(project, manifest)
    if data is None:
        yield str(reason)
        return
    folder = f"{manifest.folder}/{EVIDENCE}"
    statuses = step_statuses(data)
    missing = [f"{step} ({statuses.get(step, 'not run')})" for step in ORDER]
    missing = [item for item in missing if not item.endswith("(pass)")]
    if missing:
        run = f"Run: harness verify {manifest.data.get('id')}"
        yield f"`{folder}/{SUMMARY}` does not show every step passing: {', '.join(missing)}. {run}"
    versions = (data.get("versions") or {}).get("bindings") or []
    if sum(1 for item in versions if item.get("layer") == "transform") < 2:
        yield "The evidence names one transform binding only. Install the second one for V5b."
    try:
        dirty = has_local_changes(project.root, folder)
        open_files = [
            path for path in migration_files(project, manifest) if not _committed(project, path)
        ]
    except ConfigError:
        dirty, open_files = True, []  # no Git: nothing is committed
    if dirty:
        yield f"`{folder}/` has changes that are not committed. Commit the evidence first."
    if open_files:
        yield f"The evidence stands for files that are not committed: {', '.join(open_files)}."


def _committed(project: Project, path: str) -> bool:
    """Compare a file with HEAD itself: the index can be told to hide a change."""
    content = show_file(project.root, "HEAD", path)
    return content is not None and content_digest(content) == file_digest(project.root / path)
