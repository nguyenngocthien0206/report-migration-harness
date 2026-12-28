"""Computes a report on the reference engine, renders it and checks each binding (SPEC 40.2)."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.connect import open_database
from harness.core.project import Project
from harness.core.registry import load, require
from harness.core.report.compute import MAX_ROWS, compute
from harness.core.report.conformance import check_outputs
from harness.core.report.job import compile_report
from harness.core.report.models import ReportJob, Results
from harness.core.transform.schemas import Prefixes
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import ExecContext, Finding, RenderResult

PLATFORM = "duckdb"  # the reference engine


@dataclass(slots=True)
class Checked:
    """What one binding made of a report."""

    report: str
    binding: str
    out: Path
    findings: list[Finding] = field(default_factory=list)


def computed(root: Path, job: ReportJob) -> Results:
    """Compute the numbers of a report from the marts of the reference engine."""
    if job.platform != PLATFORM:
        raise ConfigError(
            f"{job.id}: the numbers of a report are computed on `{PLATFORM}` only; `{job.env}` "
            f"runs on `{job.platform}`."
        )
    target = open_database(PLATFORM, f"duckdb:///{root / job.database}", PLATFORM)
    try:
        return compute(job, lambda sql: target.query(sql, max_rows=MAX_ROWS))
    finally:
        target.close()


def render(root: Path, job: ReportJob, results: Results, binding: str, out: Path) -> RenderResult:
    """Render a report with one binding into an empty folder and check its files."""
    tool = load("report", binding)()
    artifact = {"job": job, "results": results}
    profile = {"name": job.platform, "database": str(root / job.database)}
    report = tool.supports(artifact, profile)
    if not report.supported:
        problems = "; ".join(f"{k}: {v}" for k, v in sorted(report.unsupported_fields.items()))
        raise CheckFailedError(f"`{binding}` cannot show {job.id}: {problems}")
    shutil.rmtree(out, ignore_errors=True)
    result: RenderResult = tool.render(artifact, profile, out)
    if problems := tool.validate(out):
        raise CheckFailedError(f"{job.id} through `{binding}`: {problems[0].message}")
    return result


def check(root: Path, job: ReportJob, results: Results, binding: str, out: Path) -> Checked:
    """Render a report with one binding, read it back and compare it with the computed numbers."""
    render(root, job, results, binding, out)
    context = ExecContext(env=job.env, sandbox=str(root / job.database), root=root)
    values = {item.name: item.value for item in job.parameters}
    outputs = load("report", binding)().read(out, context, values)
    partial = require("report", binding).target_status == "render_only"
    found = check_outputs(job, results, outputs, binding, partial=partial)
    return Checked(job.id, binding, out, found)


def check_built(item: Checked, job: ReportJob, results: Results) -> bool:
    """Build what was rendered and compare the numbers of the built report.

    Return False when the binding has nothing to build.
    """
    tool = load("report", item.binding)()
    read_built = getattr(tool, "read_built", None)
    if read_built is None:
        return False
    done = tool.execute(item.out, None)
    item.findings += done.findings
    if done.success:
        name = f"{item.binding} (built)"
        item.findings += check_outputs(job, results, read_built(item.out), name)
    return True


@dataclass(slots=True)
class Reports:
    """Compiles and computes reports, each set of parameter values once."""

    project: Project
    config: ProjectConfig
    env: str = "dev"
    transform_binding: str | None = None
    prefix: Prefixes | None = None
    done: dict[str, tuple[ReportJob, Results]] = field(default_factory=dict)

    def get(
        self, report: str, parameters: Mapping[str, Any] | None = None
    ) -> tuple[ReportJob, Results]:
        """Return a report with its numbers."""
        job = compile_report(
            self.project,
            self.config,
            report,
            self.env,
            binding=self.transform_binding,
            prefix=self.prefix,
            parameters=parameters,
        )
        values = {item.name: item.value for item in job.parameters}
        name = f"{report} {sorted(values.items())}"
        if name not in self.done:
            self.done[name] = (job, computed(self.project.root, job))
        return self.done[name]


def check_all(
    reports: Reports,
    wanted: Sequence[tuple[str, Mapping[str, Any] | None]],
    bindings: Sequence[str],
    work: Path,
    report_problem: Callable[[str, str], None],
) -> list[Checked]:
    """Check every wanted report with every binding.

    A report that cannot be compiled or computed is a problem, and the others are still checked.
    """
    found: list[Checked] = []
    seen: set[int] = set()
    for number, (name, parameters) in enumerate(wanted, 1):
        try:
            job, results = reports.get(name, parameters)
        except (CheckFailedError, ConfigError) as error:
            report_problem(name, str(error))
            continue
        if id(results) in seen:
            continue
        seen.add(id(results))
        for binding in bindings:
            try:
                found.append(
                    check(
                        reports.project.root,
                        job,
                        results,
                        binding,
                        work / f"{job.slug}_{number}" / binding,
                    )
                )
            except CheckFailedError as error:
                report_problem(name, str(error))
    return found
