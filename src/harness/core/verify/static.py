"""The steps that read files only: V1 standards, V2 integrity, V3 canonical SQL (SPEC 11)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

from harness.core.artifacts.migration import missing_fields
from harness.core.lint import lint
from harness.core.oracle import oracle_hash, recorded_hash
from harness.core.project import Artifact, Project, files_of
from harness.core.protection import main_state, reached
from harness.core.sql.files import check_file
from harness.core.standards import check_standards
from harness.core.verify.scope import ingestion_files, migration_files, sql_files
from harness.core.verify.steps import StepResult
from harness.interfaces import Finding


def standards(project: Project, manifest: Artifact, today: date) -> StepResult:
    """V1: the standards engine on the files of the migration, waivers applied."""
    step = StepResult("V1")
    paths = [project.root / path for path in migration_files(project, manifest)]
    report = check_standards(project.root, paths, today=today)
    for item in report.findings:
        if item.waived_by is not None:
            continue  # a waived finding is in `harness standards check`, not in the evidence
        step.add(item.finding)
    return step


def integrity(project: Project, manifest: Artifact) -> StepResult:
    """V2: schemas and references, the state's fields, the oracle hash and the postfilter."""
    step = StepResult("V2")
    paths = [Path(project.root / path) for path in migration_files(project, manifest)]
    step.extend(lint(project.root, paths).findings)
    state = main_state(manifest.data)
    if state is not None:
        for message in missing_fields(manifest.data, state):
            step.add(
                _finding("V2/state", f"{message}.", f"Fill it in, as `{state}` asks.", manifest)
            )
    approved = recorded_hash(manifest)
    if approved is not None and approved.value is not None:
        current = oracle_hash(project, manifest, approved.state)
        if current != approved.value:
            step.add(
                _finding(
                    "V2/oracle",
                    f"The oracle is not the one approved for `{approved.state}`: "
                    f"{current} instead of {approved.value}.",
                    "Restore the approved files; an approved change goes back through the gate.",
                    manifest,
                )
            )
    if state is None or not reached(state, "extracted"):
        step.notes.append("No legacy bundle yet, so the postfilter is checked from `extracted` on.")
    else:
        step.extend(list(_postfilter(project, manifest)))
    return step


def _postfilter(project: Project, manifest: Artifact) -> Iterator[Finding]:
    """A workbook that filters the numbers outside SQL needs `legacy.oracle.postfilter`."""
    oracle = (manifest.data.get("legacy") or {}).get("oracle") or {}
    if oracle.get("postfilter"):
        return
    for path in files_of(manifest.data, "legacy.workbooks.*", manifest.folder):
        bundle = project.artifacts.get(path)
        if bundle is None:
            continue
        for pivot in bundle.data.get("pivots") or []:
            for item in (pivot or {}).get("filters") or []:
                if (item or {}).get("selected"):
                    yield _finding(
                        "V2/postfilter",
                        f"Pivot `{pivot.get('name')}` of {path} filters `{item.get('field')}` "
                        "outside SQL, and the manifest has no `legacy.oracle.postfilter`.",
                        "Write the owner-approved SQL equivalent of the filter (SPEC 5.3).",
                        manifest,
                    )


def canonical_sql(project: Project, manifest: Artifact) -> StepResult:
    """V3: every SQL file of the migration's transforms passes `harness sql check`."""
    step = StepResult("V3")
    files = sql_files(project, manifest)
    if not files:
        step.notes.append("The manifest lists no transform with SQL.")
    for path in files:
        step.extend(check_file(project, path))
    return step


def coverage(project: Project, manifest: Artifact) -> list[Finding]:
    """V4: every table the legacy object reads has an ingestion spec of the migration."""
    bundles = files_of(manifest.data, "legacy.bundle", manifest.folder)
    bundle = project.artifacts.get(bundles[0]) if bundles else None
    if bundle is None:
        return []
    covered = set()
    for path in ingestion_files(project, manifest):
        source = project.artifacts[path].data.get("source") or {}
        obj = source.get("object") or {}
        if obj.get("table"):
            covered.add(f"{obj.get('schema', '')}.{obj['table']}".lower())
    lineage = bundle.data.get("lineage") or {}
    found = []
    for table in lineage.get("reads") or []:
        parts = str(table).lower().split(".")
        if ".".join(parts[-2:]) not in covered:
            found.append(
                _finding(
                    "V4/coverage",
                    f"The legacy object reads {table}, which no ingestion spec of the migration "
                    "loads.",
                    "Write an ingestion spec for it and list it under `ingestion`.",
                    manifest,
                )
            )
    return found


def has_bundle(project: Project, manifest: Artifact) -> bool:
    """Tell whether the legacy bundle of the migration exists."""
    bundles = files_of(manifest.data, "legacy.bundle", manifest.folder)
    return bool(bundles) and bundles[0] in project.artifacts


def _finding(rule: str, message: str, hint: str, manifest: Artifact) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=manifest.path)
