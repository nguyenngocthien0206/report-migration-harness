"""Remembers which spec and SQL a relation was built from, in `.harness/builds/`.

The levels of a column follow the SQL of today. A table that other SQL filled may hold anything, so
an agent does not read it before it is built again.
"""

from __future__ import annotations

import hashlib
import json

from harness.core.loading import read_text
from harness.core.project import Artifact, Project, files_of
from harness.core.transform.models import TransformJob
from harness.core.writing import write_text

BUILDS = ".harness/builds"


def digest_of(project: Project, spec: Artifact) -> str:
    """Return the hash of a spec and its SQL."""
    parts = [json.dumps(spec.data, sort_keys=True, ensure_ascii=False, default=str)]
    for path in files_of(spec.data, "sql", spec.folder):
        file = project.root / path
        parts.append(read_text(file) if file.is_file() else "")
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def record_build(project: Project, job: TransformJob, *, full_refresh: bool) -> None:
    """Note what a relation is about to be built from.

    A relation that keeps rows between runs also keeps the ones that earlier SQL wrote.
    """
    spec = project.by_id("transform").get(job.id)
    if spec is None:  # a reference table: its data is a file of the project
        return
    found = {digest_of(project, spec)}
    if not full_refresh and (job.state_key or job.materialization == "incremental"):
        found.update(recorded(project, job.schema_name, job.name) or ())
    text = json.dumps({"transform": job.id, "built_from": sorted(found)}, indent=2) + "\n"
    write_text(project.root / BUILDS / f"{job.schema_name}.{job.name}.json", text)


def recorded(project: Project, schema: str, name: str) -> tuple[str, ...] | None:
    """Return the hashes that a relation was built from, None when nothing was noted."""
    file = project.root / BUILDS / f"{schema}.{name}.json"
    try:
        data = json.loads(read_text(file)) if file.is_file() else None
    except ValueError:
        return ()
    found = data.get("built_from") if isinstance(data, dict) else None
    return tuple(map(str, found)) if isinstance(found, list) else None if data is None else ()
