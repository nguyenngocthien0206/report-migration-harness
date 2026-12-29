"""Remembers what a relation was built from, in `.harness/builds/`.

The levels of a column follow the SQL of today. A table that other SQL filled may hold anything, so
an agent does not read it before it is built again. The same holds for a table that was filled from
such a table, so the hash of a relation covers the relations that it read.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping

from harness.core.loading import read_text
from harness.core.project import Project, files_of
from harness.core.refdata.data import refdata_files
from harness.core.transform.graph import upstream
from harness.core.transform.models import TransformJob
from harness.core.writing import write_text

BUILDS = ".harness/builds"
UNFINISHED = "unfinished"  # a build started and nobody knows what it left behind


def digest_of(project: Project, name: str) -> str:
    """Return the hash of a relation that is built, with all it reads, from the files of now."""
    parents = {parent: [digest_of(project, parent)] for parent in upstream(project, name)}
    return _hash(project, name, parents)


def _hash(project: Project, name: str, parents: Mapping[str, Iterable[str]]) -> str:
    """Return the hash of a transform with its SQL, or reference data, and of what it read."""
    spec = project.by_id("transform").get(name)
    if spec is not None:
        parts = [json.dumps(spec.data, sort_keys=True, ensure_ascii=False, default=str)]
        files = files_of(spec.data, "sql", spec.folder)
    else:
        parts, files = [], refdata_files(project, name)
    for path in files:
        file = project.root / path
        parts.append(read_text(file) if file.is_file() else "")
    parts += [json.dumps([parent, sorted(found)]) for parent, found in sorted(parents.items())]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


def _made(project: Project, job: TransformJob, run: Mapping[str, TransformJob]) -> str:
    """Return the hash of a relation that is built from its inputs as they are now."""
    parents = {}
    for parent in upstream(project, job.id):
        place = run.get(parent)
        noted = recorded(project, place.schema_name, place.name) if place is not None else None
        parents[parent] = noted or ()
    return _hash(project, job.id, parents)


def build_started(
    project: Project, jobs: Iterable[TransformJob], run: Mapping[str, TransformJob]
) -> None:
    """Note that these relations are being written, before a binding touches them.

    `run` has every job of the run by id: the relations that these ones read are among them.
    """
    for job in jobs:
        before = recorded(project, job.schema_name, job.name) or ()
        _write(project, job, {*before, _made(project, job, run), UNFINISHED})


def build_finished(
    project: Project,
    jobs: Iterable[TransformJob],
    run: Mapping[str, TransformJob],
    *,
    full_refresh: bool = False,
) -> None:
    """Note what is in these relations now that the build succeeded.

    A relation that keeps rows between runs also keeps the ones that earlier SQL wrote.
    """
    for job in jobs:
        found = {_made(project, job, run)}
        if not full_refresh and (job.state_key or job.materialization == "incremental"):
            found.update(recorded(project, job.schema_name, job.name) or ())
        _write(project, job, found - {UNFINISHED})


def _write(project: Project, job: TransformJob, found: set[str]) -> None:
    text = json.dumps({"built_by": job.id, "built_from": sorted(found)}, indent=2) + "\n"
    write_text(project.root / BUILDS / f"{job.schema_name}.{job.name}.json", text)


def recorded(project: Project, schema: str, name: str) -> tuple[str, ...] | None:
    """Return the hashes that a relation was built from, None when nothing was noted."""
    file = project.root / BUILDS / f"{schema}.{name}.json"
    if not file.is_file():
        return None
    try:
        found = json.loads(read_text(file)).get("built_from")
    except (ValueError, AttributeError):
        return ()
    return tuple(map(str, found)) if isinstance(found, list) else ()
