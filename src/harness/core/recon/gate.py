"""What reconciliation says about a state: evidence of L0 and L1, and open breaks (SPEC 9, 25.4)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from harness.core.config import load_config
from harness.core.project import Artifact, Project
from harness.core.recon.breaks import open_critical, open_store
from harness.core.recon.scope import migration_recons
from harness.core.verify.scope import EVIDENCE, SUMMARY, current_evidence, step_statuses
from harness.errors import ConfigError

# An open critical break of the migration keeps these states closed: G3, G4 and G5.
BREAK_STATES = ("verified", "approved", "cut_over")
LANDING_LEVELS = ("rec.l0.", "rec.l1.")


def ingestion_problems(project: Project, manifest: Artifact) -> Iterator[str]:
    """Yield why ingestion is not proven: V4 and every L0 and L1 pass on the current files."""
    path = f"{manifest.folder}/{EVIDENCE}/{SUMMARY}"
    data, reason = current_evidence(project, manifest)
    if data is None:
        yield str(reason)
        return
    run = f"Run: harness verify {manifest.data.get('id')}"
    if step_statuses(data).get("V4") != "pass":
        yield f"`{path}` does not show V4 passing. {run}"
    wanted = [name for name in migration_recons(project, manifest) if _lands(name)]
    if not wanted:
        yield "The migration has no ingestion spec and no staging transform to reconcile."
    summary = data.get("reconciliation")
    recons = summary.get("recons") if isinstance(summary, dict) else None
    passed = {
        str(item.get("id"))
        for item in recons or []
        if isinstance(item, dict) and item.get("passed") is True
    }
    if missing := [f"`{name}`" for name in wanted if name not in passed]:
        yield f"`{path}` does not show {', '.join(missing)} passing. {run}"


def _lands(name: str) -> bool:
    return name.startswith(LANDING_LEVELS)


def break_problems(project: Project, manifest: Artifact, env: Mapping[str, str]) -> Iterator[str]:
    """Yield the critical breaks of the migration that nobody settled, in any environment."""
    try:
        store = open_store(project, load_config(project.root, env))
    except ConfigError as error:
        yield f"The open breaks cannot be read: {error}"
        return
    for item in open_critical(store, migration_recons(project, manifest)):
        yield (
            f"The critical break `{item.id}` of `{item.recon_id}` in `{item.env}` is "
            f"{item.status}. Settle it first. See: harness breaks show {item.id} --env {item.env}"
        )
