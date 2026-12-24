"""Runs one ingestion spec: compile, adapt to the source of today, load, check (SPEC 5.5, 25.1)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.ingestion.evolution import Change, evolve
from harness.core.ingestion.job import compile_job, read_spec, read_typemap
from harness.core.ingestion.l0 import Check
from harness.core.ingestion.models import Job
from harness.core.ingestion.observe import Landing, observe
from harness.core.ingestion.sides import Sides, partition_of, read_sides
from harness.core.ingestion.sources import highest_cursor
from harness.core.ingestion.types import difference, parse_type
from harness.core.planner import choose, preferences
from harness.core.project import Project
from harness.core.registry import discover_bindings, load, require
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import BindingInfo, ColumnInfo, ExecContext, ExecResult

LOCAL = ".local/"


@dataclass(frozen=True, slots=True)
class Quality:
    """One of the `quality_on_land` checks."""

    check: str
    passed: bool
    detail: str = ""


@dataclass(slots=True)
class RunReport:
    """What a run did."""

    spec: str
    binding: str
    platform: str
    env: str
    relation: str
    build: str
    result: ExecResult
    changes: tuple[Change, ...] = ()
    checks: list[Check] = field(default_factory=list)
    quality: list[Quality] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    preferred: bool = True  # loaded with the planned binding, not one that is only compared
    sides: Sides | None = None

    @property
    def reconciled(self) -> bool:
        """Tell whether the source and landing agree."""
        return all(check.passed for check in self.checks)

    @property
    def passed(self) -> bool:
        """Tell whether everything agrees."""
        return self.reconciled and all(item.passed for item in self.quality)


def run_ingestion(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    name: str,
    *,
    binding: str | None = None,
    env: str = "dev",
    prefix: str | None = None,
) -> RunReport:
    """Run a spec with the preferred binding, or with another one in a sandbox schema.

    `prefix` replaces the schema prefix of landing, for the sandbox of a migration.
    """
    if env != "dev":
        raise ConfigError(f"This command only writes to `dev`, not to `{env}`. Others need a gate.")
    spec = read_spec(project, name)
    job = compile_job(project, config, name, env, prefix=prefix)
    if job.target.platform != "duckdb":
        raise ConfigError("This command only writes to DuckDB, the reference engine.")
    first = choose(project, config, job).binding
    chosen = binding or first
    if chosen is None:
        raise ConfigError(f"{name}: no binding supports this spec. Run: harness plan {name}")
    if chosen != first:
        job = compile_job(project, config, name, env, binding=chosen, prefix=prefix)
    _check_binding(config, job, chosen)
    root = project.root
    if not (root / job.target.database).resolve().is_relative_to((root / LOCAL).resolve()):
        raise ConfigError(f"The landing database must be below `{LOCAL}`.")
    secrets = resolve_secrets(config, job, environ)
    changes: tuple[Change, ...] = ()
    missing: tuple[str, ...] = ()
    with Landing(job, root) as landing:
        observed = observe(job, root, secrets, landing)
        landed = landing.columns()
        if observed is not None:
            typemap = read_typemap(project, job.target.platform)
            evolved = evolve(job, observed, landed, typemap, spec.load.columns.exclude)
            job, changes, missing = evolved.job, evolved.changes, evolved.warnings
        _check_landing(job, landed, chosen)
    build = Path("build", "ingestion", chosen, job.target.platform, name)
    tool = load("ingestion", chosen)()
    tool.render(job.model_dump(mode="json"), {"name": job.target.platform}, root / build)
    if problems := tool.validate(root / build):
        raise CheckFailedError(f"{build}: {problems[0].message}")
    # Before the load: what the source has now must be in landing after it.
    incremental = job.source.type == "database" and job.mode == "incremental"
    highest = highest_cursor(job, root, secrets) if incremental else None
    context = ExecContext(env=env, sandbox=job.target.schema_name, root=root, secrets=secrets)
    result: ExecResult = tool.execute(root / build, context)
    report = RunReport(
        spec=name,
        binding=chosen,
        platform=job.target.platform,
        env=env,
        relation=f"{job.target.schema_name}.{job.target.table}",
        build=build.as_posix(),
        result=result,
        preferred=chosen == first,
        changes=changes,
        warnings=[
            f"`{column.source}` is rounded to {column.scale} decimals, as `type_overrides` says."
            for column in job.columns
            if column.rounds
        ]
        + [f"{c.detail} Policy: {c.policy}." for c in changes if c.policy == "ignore"]
        + [*missing, *(item.message for item in result.findings)],
    )
    # Rows that came during the load are not missing: they come with the next run.
    report.sides = read_sides(job, root, secrets, partition_of(project, job), highest)
    report.checks = report.sides.checks
    report.warnings += report.sides.warnings
    _check_quality(job, root, spec.quality_on_land, report)
    return report


def _check_binding(config: ProjectConfig, job: Job, name: str) -> None:
    """Refuse a binding that is for another source, missing, or cannot do what the spec asks."""
    if name not in preferences(config, job.source.type, job.target.platform):
        raise ConfigError(
            f"harness.yaml has no ingestion binding `{name}` for {job.source.type} sources."
        )
    require("ingestion", name)
    support = load("ingestion", name)().supports(
        job.model_dump(mode="json"), {"name": job.target.platform}
    )
    if not support.supported:
        reasons = "; ".join(f"`{key}`: {why}" for key, why in support.unsupported_fields.items())
        raise ConfigError(f"{job.spec}: `{name}` does not support {reasons}.")


def resolve_secrets(config: ProjectConfig, job: Job, environ: Mapping[str, str]) -> dict[str, str]:
    """Return the secrets that the job needs. The demo database has a default and needs none."""
    resolver = load("secrets", config.secrets.binding)(environ)
    default = job.database.default_address if job.source.type == "database" else None
    found = {}
    for name in job.secret_names():
        try:
            found[name] = resolver.resolve(name)
        except ConfigError:
            if default is None or not default.startswith("duckdb:"):
                raise
    return found


def _check_landing(job: Job, landed: Sequence[ColumnInfo], binding: str) -> None:
    """Refuse a landing table of another binding, or with other types than the contract."""
    here = {item.name for item in landed}
    own = {info.name: _own_columns(info, job) for info in discover_bindings("ingestion")}
    others = {name for columns in own.values() for name in columns} - own[binding]
    if here and (own[binding] - here or others & here):
        raise CheckFailedError(
            f"{job.spec}: {job.target.relation} was not made by `{binding}`. Each binding has "
            "columns of its own. Drop the table and load it again, or go back to the binding "
            "that made it."
        )
    types = {item.name: parse_type(item.physical_type) for item in landed}
    for column in job.columns:
        have, want = types.get(column.name), parse_type(column.type)
        if have and want and difference(have, want):
            raise CheckFailedError(
                f"{job.spec}: `{column.name}` in landing is no {column.type}. The contract changed "
                f"since the table was made. Drop {job.target.relation} and load it again."
            )


def _own_columns(info: BindingInfo, job: Job) -> set[str]:
    """Return the columns that a binding adds to a table of this kind of source."""
    return {
        name
        for name in info.landing_columns
        if job.source.type == "file" or not name.startswith("_source_")
    }


def _check_quality(job: Job, root: Path, wanted: list[Any], report: RunReport) -> None:
    """Run the `quality_on_land` checks of the spec."""
    keys = ", ".join(f'"{name}"' for name in job.keys)
    empty = " or ".join(f'"{name}" is null' for name in job.keys)
    with Landing(job, root) as landing:
        for check in wanted:
            if check == "row_count_vs_source":
                report.quality.append(
                    Quality(check, all(c.passed for c in report.checks if c.check == "row_count"))
                )
                continue
            if not job.keys:
                raise ConfigError(f"{job.spec}: `{check}` needs `load.primary_key`.")
            sql = f"select count(*) from {{table}} where {empty}"  # noqa: S608
            if check == "pk_unique":
                same = f"select 1 from {{table}} group by {keys} having count(*) > 1"  # noqa: S608
                sql = f"select count(*) from ({same})"  # noqa: S608
            found = landing.values(sql)
            count = found[0][0] if found else 0
            report.quality.append(Quality(check, not count, f"{count} keys" if count else ""))
