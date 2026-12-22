"""Runs one ingestion spec: compile, adapt to the source of today, load, check (SPEC 5.5, 25.1)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.ingestion.evolution import Change, evolve
from harness.core.ingestion.job import compile_job, read_spec, read_typemap
from harness.core.ingestion.l0 import Check, compare, newest_per_key, summarize
from harness.core.ingestion.models import Job
from harness.core.ingestion.observe import Landing, observe
from harness.core.ingestion.sources import (
    api_rows,
    cursor_parameter,
    cursor_place,
    highest_cursor,
    list_files,
    open_source,
    read_file,
    select_statement,
    since_text,
    table_rows,
)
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
        changes=changes,
        warnings=[
            f"`{column.source}` is rounded to {column.scale} decimals, as `type_overrides` says."
            for column in job.columns
            if column.rounds
        ]
        + [f"{c.detail} Policy: {c.policy}." for c in changes if c.policy == "ignore"]
        + [*missing, *(item.message for item in result.findings)],
    )
    _reconcile(job, root, secrets, report, highest)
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


def _reconcile(
    job: Job, root: Path, secrets: Mapping[str, str], report: RunReport, highest: Any
) -> None:
    """Read both sides again and compare them. No landing table counts as an empty one.

    `highest` is the highest cursor value that the source had before the load.
    """
    with Landing(job, root) as landing:
        if job.source.type == "file":
            _reconcile_files(job, root, secrets, landing, report)
            return
        here = summarize(job, landing.rows())
        if job.source.type == "api":
            since = since_text(job, job.initial) if job.mode == "incremental" else None
            rows = api_rows(job, secrets, since, strict=False)
            report.checks = compare(job, summarize(job, rows), here)
            return
        # Rows that came during the load are not missing: they come with the next run.
        # They are left out here and not in the query: landing cuts a time to microseconds, so the
        # last row of a finer source would be above its own limit.
        last = max((v for v in (highest, here.highest) if v is not None), default=None)
        conditions, params = [], {}
        if job.mode == "incremental" and job.initial is not None:
            # A row without a cursor value never loads, so it has to show up here.
            conditions.append(f"({{cursor}} >= {cursor_place(job, 'first')} or {{cursor}} is null)")
            params["first"] = cursor_parameter(job, job.initial)
        source = open_source(job, root, secrets)
        try:
            rows = table_rows(job, source, select_statement(job, *conditions), params)
            cursor = job.cursor if job.mode == "incremental" and last is not None else None
            if cursor:
                rows = (row for row in rows if row[cursor] is None or row[cursor] <= last)
            report.checks = compare(job, summarize(job, rows), here)
        finally:
            source.close()


def _reconcile_files(
    job: Job, root: Path, secrets: Mapping[str, str], landing: Landing, report: RunReport
) -> None:
    """Compare per file. A file that left the folder cannot be compared any more."""
    key = job.files.key
    landed = landing.files()
    names = {checksum: name for name, checksum in sorted(landed, reverse=True)}
    rows: list[Mapping[str, Any]] = []
    checksums: dict[str, tuple[str, list[str]]] = {}
    seen = set()
    for file in list_files(job, root, secrets):
        if file.identity(key) in seen:
            continue  # a copy of a file that counts once
        seen.add(file.identity(key))
        # Without the name in the key, landing may know this file under an older name.
        label = file.name if "name" in key else names.get(file.checksum, file.name)
        found = [{**row, "_source_file": label} for row in read_file(job, file)[1]]
        rows += found
        if found:
            there = [c for name, c in landed if name == label]
            if "checksum" in key:
                there = [c for c in there if c == file.checksum]
            checksums[label] = (file.checksum, there)
    if gone := {name for name, _ in landed} - set(checksums):
        report.warnings.append(f"{len(gone)} loaded files are not in the folder any more.")
    if "name" in key and "checksum" in key:
        old = {pair for pair in landed if pair[0] in checksums and pair[1] != checksums[pair[0]][0]}
        if old:
            report.warnings.append(
                f"Landing keeps older versions of files ({len(old)}). L0 does not compare them."
            )
    if job.strategy == "merge":
        rows = newest_per_key(job, rows)
        kept = {str(row["_source_file"]) for row in rows}
        checksums = {name: pair for name, pair in checksums.items() if name in kept}
    here = (
        row
        for row in landing.rows(["_source_file", "_source_checksum"])
        if row["_source_file"] in checksums
        and ("checksum" not in key or row["_source_checksum"] == checksums[row["_source_file"]][0])
    )
    report.checks = compare(
        job, summarize(job, rows, "_source_file"), summarize(job, here, "_source_file"), checksums
    )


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
