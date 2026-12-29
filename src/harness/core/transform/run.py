"""Builds transforms with one binding and checks every result against its contract (SPEC 5.6, 12).

The checks here read the database themselves, so they never take a binding's word for the result.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.connect import open_database
from harness.core.ingestion.job import read_typemap
from harness.core.planner import read_profile
from harness.core.project import Project
from harness.core.registry import load, require
from harness.core.transform.builds import build_finished, build_started
from harness.core.transform.graph import build_order, levels
from harness.core.transform.job import compile_job, period_column
from harness.core.transform.models import TransformJob
from harness.core.transform.plan import (
    as_artifacts,
    bindings_of,
    built_twice,
    plan_transform,
    reasons_against,
)
from harness.core.transform.schemas import default_binding, schema_prefix
from harness.core.transform.state import (
    bridge_problem,
    calendar_problem,
    history_problem,
    now,
    skip_reason,
    source_problem,
)
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import ExecContext, ExecResult

LOCAL = ".local/"


@dataclass(frozen=True, slots=True)
class Check:
    """One check of a built relation."""

    check: str
    passed: bool
    detail: str = ""


@dataclass(slots=True)
class TransformReport:
    """What the build of one transform, or the load of one reference table, did."""

    id: str
    binding: str
    relation: str
    materialization: str
    build: str
    rows: int = 0
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Tell whether every check passed."""
        return all(check.passed for check in self.checks)


@dataclass(slots=True)
class BuildReport:
    """What one `harness transform build` did, in build order."""

    env: str
    binding: str
    run_at: datetime | None = None
    transforms: list[TransformReport] = field(default_factory=list)
    refdata: list[TransformReport] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Tell whether every transform and every reference table passed."""
        return all(report.passed for report in (*self.refdata, *self.transforms))


def build_transforms(
    project: Project,
    config: ProjectConfig,
    ids: list[str] | None = None,
    *,
    binding: str | None = None,
    env: str = "dev",
    full_refresh: bool = False,
    run_at: datetime | None = None,
) -> BuildReport:
    """Build transforms and the ones they read, in order, and stop at the first that fails.

    `run_at` is the time of the run in UTC, by default now. History starts and ends versions at it.
    """
    run_at = run_at or now()
    if env != "dev":
        raise ConfigError(f"This command only writes to `dev`, not to `{env}`. Others need a gate.")
    platform = str(config.environments.dev.platform)
    if platform != "duckdb":
        raise ConfigError("This command only writes to DuckDB, the reference engine.")
    chosen = binding or default_binding(config, platform)
    if chosen not in bindings_of(config, platform):
        raise ConfigError(f"harness.yaml has no transform binding `{chosen}`.")
    require("transform", chosen)
    order = build_order(project, ids or None)
    if not order:
        raise ConfigError("There is no transform to build.")
    profile = read_profile(project, platform)
    jobs, warnings = [], {}
    for name in order:
        # Compiled first, so that SQL outside the canonical catalog is a failed check (exit 1).
        job = compile_job(project, config, name, env, binding=chosen)
        reasons = reasons_against(project, config, name, chosen, profile)
        if reasons:
            raise ConfigError(f"{name}: `{chosen}` cannot build it: {'; '.join(reasons)}")
        (plan,) = plan_transform(project, config, name, platform)
        if not plan.passed:
            item = next(p for p in plan.physical if not (p.supported or p.optional))
            raise ConfigError(f"{name}: `physical.{item.item}` is not possible: {item.detail}.")
        jobs.append(job)
        warnings[name] = plan.warnings
    if twice := built_twice(jobs):
        raise CheckFailedError(f"{twice}. Give one another `physicalName` in its contract.")
    root = project.root
    for job in jobs:
        if not (root / job.database).resolve().is_relative_to((root / LOCAL).resolve()):
            raise ConfigError(f"{job.id}: the target database must be below `{LOCAL}`.")
    build = Path("build", "transform", chosen, platform)
    out = root / build
    tool = load("transform", chosen)()
    shutil.rmtree(out, ignore_errors=True)
    tool.render(as_artifacts(jobs), {"name": platform}, out)
    if problems := tool.validate(out):
        raise CheckFailedError(f"{build}: {problems[0].message}")
    report = BuildReport(env=env, binding=chosen, run_at=run_at)
    by_id = {job.id: job for job in jobs}
    for level in levels(project, [job.id for job in jobs]):
        batch = [by_id[name] for name in level]
        left: dict[str, str] = {}
        for job in batch:
            check_types(project, job, root)
            reason = None if full_refresh else prepare(job, root, run_at)
            if reason:
                left[job.id] = reason
        context = ExecContext(
            env=env,
            sandbox=schema_prefix(config, env, chosen, platform),
            root=root,
            select=tuple(name for name in level if name not in left),
            full_refresh=full_refresh,
            run_at=run_at,
        )
        written = [by_id[name] for name in context.select]
        build_started(project, written, by_id)
        result = tool.execute(out, context) if context.select else ExecResult(success=True)
        if not result.success:
            detail = "; ".join(item.message for item in result.findings) or "no detail"
            raise CheckFailedError(f"{', '.join(level)}: `{chosen}` failed: {detail}")
        build_finished(project, written, by_id, full_refresh=full_refresh)
        for job in batch:
            done = TransformReport(
                id=job.id,
                binding=chosen,
                relation=job.relation,
                materialization=job.materialization,
                build=build.as_posix(),
                warnings=[
                    *warnings[job.id],
                    *([left[job.id]] if job.id in left else []),
                    *(
                        ["--full-refresh dropped its history"]
                        if full_refresh and job.history
                        else []
                    ),
                    *(item.message for item in result.findings),
                ],
            )
            done.rows, done.checks = check_output(job, root)
            (report.transforms if job.rows is None else report.refdata).append(done)
            if not done.passed:
                return report
    return report


def _open(job: TransformJob, root: Path) -> Any:
    """Open the target read-only. A binding that writes runs only while this is closed."""
    return open_database(job.platform, f"duckdb:///{root / job.database}", "duckdb")


def check_types(project: Project, job: TransformJob, root: Path) -> None:
    """Refuse a SELECT whose columns are not those of the contract, before anything is built.

    A column must come out of the SQL as a type the typemap accepts for its logical type, so the
    cast that the binding writes never turns one kind of value into another.
    """
    if problems := type_problems(project, job, root):
        raise CheckFailedError(f"{job.id}: {problems[0].message}")


def prepare(job: TransformJob, root: Path, run_at: datetime) -> str | None:
    """Refuse a run that would spoil rows the relation keeps; say why there is nothing to do."""
    if not job.state_key:
        return None
    database = _open(job, root)
    try:
        return skip_reason(job, database, run_at)
    finally:
        database.close()


@dataclass(frozen=True, slots=True)
class TypeProblem:
    """A column of the SELECT that does not match the contract."""

    column: str
    message: str


def type_problems(project: Project, job: TransformJob, root: Path) -> list[TypeProblem]:
    """Describe the SELECT and compare its columns and types with the contract.

    A reference table has no SELECT, and its rows were checked against the contract when read.
    """
    if job.rows is not None:
        return []
    accept = {
        kind: [name.upper() for name in rule.accept]
        for kind, rule in read_typemap(project, job.platform).types.items()
    }
    database = _open(job, root)
    try:
        found = database.query(
            f"select column_name, column_type from (describe {job.sql})",  # noqa: S608
            max_rows=10_000,
        ).rows
    finally:
        database.close()
    names = [str(row[0]) for row in found]
    wanted = [column.name for column in job.selected]
    problems = [
        TypeProblem(name, f"the SQL gives no column `{name}` of the contract.")
        for name in wanted
        if name not in names
    ]
    managed = job.history.managed if job.history is not None else ()
    problems += [
        TypeProblem(
            name,
            f"the SQL gives `{name}`, which the pattern writes itself."
            if name in managed
            else f"the SQL gives `{name}`, which the contract lacks.",
        )
        for name in names
        if name not in wanted
    ]
    types = {str(name): str(kind) for name, kind in found}
    for column in job.selected:
        if column.name not in types:
            continue
        base = types[column.name].upper().partition("(")[0].strip()
        if base not in accept[column.kind]:
            problems.append(
                TypeProblem(
                    column.name,
                    f"`{column.name}` comes out of the SQL as {types[column.name]}, which is "
                    f"no {column.kind} of the contract. Cast it in the SQL.",
                )
            )
    if not problems and job.state_key:
        database = _open(job, root)
        try:
            repeated = source_problem(job, database)
        finally:
            database.close()
        if repeated is not None:
            problems.append(TypeProblem(job.state_key[0], f"{repeated}."))
    return problems


def check_output(job: TransformJob, root: Path) -> tuple[int, list[Check]]:
    """Read the built relation and check it against the contract."""
    database = _open(job, root)
    try:
        described = database.describe(job.schema_name, job.name)
        if not described:
            return 0, [Check("exists", False, f"{job.relation} does not exist")]
        have = [(item.name, _plain(item.physical_type)) for item in described]
        want = [(column.name, _plain(column.type)) for column in job.columns]
        checks = [
            Check(
                "columns",
                have == want,
                "" if have == want else f"has {_listed(have)}, the contract says {_listed(want)}",
            )
        ]
        relation = _quoted(job.schema_name, job.name)
        count = int(database.query(f"select count(*) from {relation}", max_rows=1).rows[0][0])  # noqa: S608
        if job.required:
            nulls = ", ".join(f"count(*) filter (where {_q(c)} is null)" for c in job.required)
            row = database.query(f"select {nulls} from {relation}", max_rows=1).rows[0]  # noqa: S608
            empty = [name for name, n in zip(job.required, row, strict=True) if n]
            checks.append(
                Check("required", not empty, f"nulls in {', '.join(empty)}" if empty else "")
            )
        keys = ", ".join(_q(name) for name in job.grain)
        same = f"select 1 from {relation} group by {keys} having count(*) > 1"  # noqa: S608
        twice = int(database.query(f"select count(*) from ({same})", max_rows=1).rows[0][0])  # noqa: S608
        detail = f"{twice} values of the grain ({', '.join(job.grain)}) appear twice"
        checks.append(Check("grain", not twice, detail if twice else ""))
        if job.pattern == "fact_periodic_snapshot" and job.snapshot_period:
            checks.append(_period_check(database, job, relation))
        if job.history is not None:
            checks.append(_checked("history", history_problem(job, job.history, database)))
        if job.weight is not None:
            checks.append(_checked("weights", bridge_problem(job, database)))
        if job.calendar is not None:
            checks.append(_checked("days", calendar_problem(job, database)))
    finally:
        database.close()
    return count, checks


def _checked(name: str, problem: str) -> Check:
    return Check(name, not problem, problem)


def _plain(text: str) -> str:
    return "".join(text.upper().split())


def _listed(columns: list[tuple[str, str]]) -> str:
    return ", ".join(f"{name} {kind}" for name, kind in columns)


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quoted(schema: str, name: str) -> str:
    return f"{_q(schema)}.{_q(name)}"


def _period_check(database: Any, job: TransformJob, relation: str) -> Check:
    """One row per entity per period: each period value is the first day of its period.

    Weeks start on Monday (ISO), or on the `week_start` of the calendar that the transform reads.
    """
    name = period_column(job)
    if name is None:
        return Check("period", True, "no date column in the grain, so periods are not checked")
    column = _q(name)
    start = f"date_trunc('{job.snapshot_period}', {column})"
    if job.snapshot_period == "week" and job.week_start == "sunday":
        start = f"date_trunc('week', {column} + 1) - interval 1 day"
    off = f"select count(*) from {relation} where cast({start} as date) <> {column}"  # noqa: S608
    wrong = int(database.query(off, max_rows=1).rows[0][0])
    period = job.snapshot_period
    detail = f"{wrong} rows have a {column} that is not the first day of its {period}"
    return Check("period", not wrong, detail if wrong else "")
