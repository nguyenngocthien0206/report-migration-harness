"""V4 ingestion coverage: lineage covered, and every full binding loads the same rows (SPEC 11)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from harness.core.artifacts.config import ProjectConfig
from harness.core.ingestion.job import compile_job
from harness.core.ingestion.run import RunReport, run_ingestion
from harness.core.planner import choose
from harness.core.project import Artifact, Project
from harness.core.reference import relation
from harness.core.registry import discover_bindings, is_installed
from harness.core.verify.coverage import coverage
from harness.core.verify.sandbox import differences
from harness.core.verify.scope import ingestion_files
from harness.core.verify.static import has_bundle
from harness.core.verify.steps import StepResult
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Finding

ENV = "dev"


@dataclass(slots=True)
class Landed:
    """What V4 loaded: the bindings used and the database of the landing."""

    bindings: list[str] = field(default_factory=list)
    databases: list[str] = field(default_factory=list)
    builds: list[str] = field(default_factory=list)


def full_bindings(project: Project, config: ProjectConfig, spec: str) -> tuple[str, list[str]]:
    """The binding `harness plan` prefers for a spec, and every full binding that can run it."""
    job = compile_job(project, config, spec, ENV)
    plan = choose(project, config, job)
    if plan.binding is None:
        raise ConfigError(f"{spec}: no binding supports this spec. Run: harness plan {spec}")
    infos = {info.name: info for info in discover_bindings("ingestion")}
    usable = [
        item.binding
        for item in plan.considered
        if item.usable
        and infos[item.binding].target_status == "full"
        and infos[item.binding].implemented
        and is_installed(infos[item.binding])
    ]
    return plan.binding, [plan.binding, *(name for name in usable if name != plan.binding)]


def ingest(
    project: Project,
    config: ProjectConfig,
    manifest: Artifact,
    base: str,
    environ: Mapping[str, str],
    *,
    compare: bool = True,
) -> tuple[StepResult, Landed]:
    """Run each ingestion spec of the migration with every full binding into the sandbox.

    Without `compare`, only the preferred binding loads, for a build without V4.
    """
    step, landed = StepResult("V4"), Landed()
    if compare and has_bundle(project, manifest):
        step.extend(coverage(project, manifest))
    elif compare:
        step.notes.append("No legacy bundle yet, so lineage coverage is checked from `extracted`.")
    specs = [
        str(project.artifacts[path].data.get("id")) for path in ingestion_files(project, manifest)
    ]
    if not specs:
        step.notes.append("The manifest lists no ingestion spec.")
    for spec in specs:
        preferred, names = full_bindings(project, config, spec)
        names = names if compare else [preferred]
        if compare and len(names) < 2:
            step.add(
                Finding(
                    rule="V4/bindings",
                    severity="warning",
                    message=f"{spec}: only `{preferred}` is a full ingestion binding here, so "
                    "nothing was compared.",
                    hint="Install a second full ingestion binding (SPEC 11, NEU-004).",
                    location="",
                )
            )
        reports: dict[str, RunReport] = {}
        for name in names:
            prefix = base if name == preferred else f"{base}{name}_"
            try:
                report = run_ingestion(
                    project, config, environ, spec, binding=name, env=ENV, prefix=prefix
                )
            except CheckFailedError as error:
                step.add(_error("V4/landing", f"{spec} with `{name}`: {error}", spec))
                continue
            reports[name] = report
            landed.builds.append(report.build)
            if name not in landed.bindings:
                landed.bindings.append(name)
            step.extend(_l0(report))
        landed.databases += [compile_job(project, config, spec, ENV).target.database]
        if preferred in reports:
            step.extend(_equal(project, config, spec, preferred, reports))
    return step, landed


def _l0(report: RunReport) -> list[Finding]:
    found = [
        _error(
            "V4/l0",
            f"{report.spec} with `{report.binding}`: {check.check} of {check.scope} is "
            f"{check.landing} in landing and {check.source} in the source.",
            report.spec,
        )
        for check in report.checks
        if not check.passed
    ]
    found += [
        _error(
            "V4/l0",
            f"{report.spec} with `{report.binding}`: `{item.check}` failed {item.detail}".strip(),
            report.spec,
        )
        for item in report.quality
        if not item.passed
    ]
    return found


def _equal(
    project: Project,
    config: ProjectConfig,
    spec: str,
    preferred: str,
    reports: Mapping[str, RunReport],
) -> list[Finding]:
    """Every other binding lands the rows of the preferred one, on the contract's columns."""
    job = compile_job(project, config, spec, ENV)
    columns = [column.name for column in job.columns]
    first = reports[preferred]
    found = []
    for name, report in reports.items():
        if name == preferred:
            continue
        left, right = (_quoted(first.relation), _quoted(report.relation))
        missing, extra = differences(project.root, job.target.database, left, right, columns)
        if missing or extra:
            found.append(
                _error(
                    "V4/equivalence",
                    f"{spec}: `{name}` lands {extra} rows that `{preferred}` does not, and "
                    f"misses {missing} of its rows.",
                    spec,
                )
            )
    return found


def _quoted(text: str) -> str:
    schema, _, name = text.partition(".")
    return relation(schema, name)


def _error(rule: str, message: str, spec: str) -> Finding:
    hint = f"Run `harness ingest run {spec}` and `harness plan {spec}` to see why."
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=spec)
