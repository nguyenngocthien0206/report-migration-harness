"""Chooses reconciliations, runs them and keeps what they found (SPEC 25.5)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.operations import ReconSpec
from harness.core.ingestion.job import read_spec
from harness.core.ingestion.run import RunReport
from harness.core.oracle import find_migration
from harness.core.project import Project, texts
from harness.core.recon.breaks import Changes, open_store, record_results, stamp
from harness.core.recon.engine import run_sql
from harness.core.recon.generate import FOLDER, Catalog, catalog
from harness.core.recon.landing import l0_result, run_l0
from harness.core.recon.model import Result
from harness.core.recon.relations import MissingRelationError, Schemas, relation_of
from harness.core.recon.scope import migration_recons
from harness.core.writing import write_text
from harness.errors import CheckFailedError, ConfigError, HarnessError

LEVELS = ("L0", "L1", "L2", "L4")
PARITY = "L3 is the parity of a migration. Run: harness verify <ID> --steps V9"


@dataclass(frozen=True, slots=True)
class Selection:
    """What to run. Nothing means every reconciliation."""

    recon: str | None = None
    level: str | None = None
    migration: str | None = None
    wave: str | None = None


@dataclass(slots=True)
class Run:
    """What one `harness recon run` did."""

    env: str
    results: list[Result] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    errors: list[tuple[str, HarnessError]] = field(default_factory=list)
    changes: Changes = field(default_factory=Changes)

    @property
    def passed(self) -> bool:
        """Tell whether everything ran that was asked for, and ties out."""
        return self.exit_code == 0

    @property
    def exit_code(self) -> int:
        """Return the worst thing that happened."""
        codes = [error.exit_code for _, error in self.errors]
        codes += [CheckFailedError.exit_code for result in self.results if not result.passed]
        return max(codes, default=0)


def run_recons(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    selection: Selection,
    env: str,
    now: datetime,
) -> Run:
    """Run the chosen reconciliations, write their breaks and keep the results for the report.

    What was asked for by name must run. Otherwise data that is not there yet is only listed. One
    that cannot run never takes the results of the others with it.
    """
    found = catalog(project, config)
    names, strict = _chosen(project, found, selection)
    run = Run(env)
    for name in names:
        if name in found.manual and not strict:
            run.skipped.append((name, f"It needs a hand-written spec: {found.manual[name]}"))
            continue
        try:
            spec = found.get(name)
            if spec.level == "L3":
                run.skipped.append((name, PARITY))
                continue
            run.results.append(run_one(project, config, environ, spec, Schemas(env=env)))
        except HarnessError as error:
            if selection.recon:
                raise
            if isinstance(error, MissingRelationError) and not strict:
                run.skipped.append((name, str(error)))
            else:
                run.errors.append((name, error))
    if not run.results and not run.errors:
        why = run.skipped[0][1] if run.skipped else "There is no such reconciliation."
        raise ConfigError(f"Nothing was compared. {why}")
    run.changes = record_results(open_store(project, config), env, run.results, now)
    for result in run.results:
        keep_result(project.root, env, result, now)
    return run


def run_one(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    spec: ReconSpec,
    schemas: Schemas,
) -> Result:
    """Run one reconciliation. It reads only."""
    if spec.level != "L0":
        return run_sql(project, config, environ, spec, schemas)
    if not spec.left.ref.startswith("ing."):
        raise ConfigError(f"{spec.id}: the left side of L0 is an ingestion spec.")
    landing = read_spec(project, spec.left.ref).landing.contract
    relation_of(project, config, landing, schemas)  # a landing that is not there lost nothing
    return run_l0(project, config, environ, spec, schemas.env, schemas.landing)


def _chosen(project: Project, found: Catalog, item: Selection) -> tuple[list[str], bool]:
    """Return ids in level order, and whether each of them must run."""
    if item.level is not None and item.level not in LEVELS:
        raise ConfigError(f"`{item.level}` is no level to run. Levels: {', '.join(LEVELS)}.")
    if sum(1 for one in (item.recon, item.migration, item.wave) if one) > 1:
        raise ConfigError("Name one of --id, --migration and --wave.")
    if item.recon and item.level:
        raise ConfigError("--id names one reconciliation already. Leave out --level.")
    if item.recon:
        return [found.get(item.recon).id], True
    everything = {*found.specs, *found.manual, *found.invalid}
    if item.migration:
        names = set(migration_recons(project, find_migration(project, item.migration)))
    elif item.wave:
        names = set()
        for migration in _wave(project, item.wave):
            names |= set(migration_recons(project, find_migration(project, migration)))
    else:
        names = everything
    if item.level:
        names = {name for name in names if name.startswith(f"rec.{item.level.lower()}.")}
    return sorted(names), bool(item.migration)


def _wave(project: Project, name: str) -> list[str]:
    wave = project.by_id("wave").get(name)
    if wave is None:
        known = ", ".join(sorted(project.ids("wave"))) or "none"
        raise ConfigError(f"Unknown wave `{name}`. Known: {known}.")
    return texts(wave.data, "migrations.*")


def run_after_load(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    report: RunReport,
    now: datetime,
) -> tuple[Result | None, Changes]:
    """Return the L0 of a load. Only the planned binding in an environment writes breaks."""
    found = catalog(project, config)
    name = f"rec.l0.{report.spec.removeprefix('ing.')}"
    if report.sides is None or name in found.manual:
        return None, Changes()
    spec, sides = found.get(name), report.sides
    if ([sides.partition.name] if sides.partition else []) != list(spec.grain):
        result = run_l0(project, config, environ, spec, report.env)  # an override has its own grain
    else:
        result = l0_result(project, spec, sides)
    if not report.preferred:
        return result, Changes()
    changes = record_results(open_store(project, config), report.env, [result], now)
    keep_result(project.root, report.env, result, now)
    return result, changes


# Results of the last run, for `harness recon report`


def results_folder(root: Path, env: str) -> Path:
    """Return the folder with the last result of every reconciliation."""
    return root / FOLDER / "results" / env


def keep_result(root: Path, env: str, result: Result, now: datetime) -> None:
    """Keep the last result of a reconciliation."""
    data = {**result.as_mapping(), "env": env, "at": stamp(now)}
    text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    write_text(results_folder(root, env) / f"{result.id}.json", text)


def read_results(root: Path, env: str) -> Sequence[dict[str, Any]]:
    """Return the last results, sorted by id."""
    folder = results_folder(root, env)
    paths = sorted(folder.glob("*.json")) if folder.is_dir() else []
    if not paths:
        raise ConfigError(f"No reconciliation ran in `{env}` yet. Run: harness recon run")
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]
