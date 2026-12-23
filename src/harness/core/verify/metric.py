"""V8 in `harness verify`: metric conformance of the migration's marts (SPEC 11).

It needs no build: the transforms run as canonical SQL on each fixture in memory. Each metric named
by a mart column also goes through every semantic binding of `bindings.semantic.default`; a binding
whose tool is not installed gives a warning and is left out (an error when none is left), a broken
tool stops verify (exit 3).
"""

from __future__ import annotations

from pathlib import Path

from harness.core.artifacts.config import ProjectConfig
from harness.core.project import Artifact, Project
from harness.core.semantic.conformance import CaseCheck, check_fixture, metric_columns
from harness.core.semantic.metrics import ResolvedMetric, resolve
from harness.core.semantic.run import test_metrics
from harness.core.verify.scope import transform_ids
from harness.core.verify.steps import StepResult
from harness.errors import BindingNotInstalledError, HarnessError, InfrastructureError
from harness.interfaces import Finding, Severity

HINT_FIXTURE = (
    "Compare the mart SQL with the metric definition: filters, units (VAT, currency), rounding "
    "after aggregation, then nulls (SPEC Appendix D)."
)
HINT_METRIC = (
    "Name a metric of a pack as <pack>/<id>@<major>, and map its entity in an `in.*` contract."
)
HINT_BINDING = "Run `harness metrics test <pack>/<id>` and fix the binding or the fixture."


def metric_step(project: Project, config: ProjectConfig, manifest: Artifact) -> StepResult:
    """V8 for every mart column of the migration that names a metric."""
    step = StepResult("V8")
    columns = metric_columns(project, transform_ids(project, manifest))
    if not columns:
        return step.skip(
            "No mart column of the migration names a `harness.metricRef`, so no metric is checked."
        )
    tested: dict[str, ResolvedMetric] = {}
    for column in columns:
        where = f"{column.contract}.{column.column}"
        try:
            metric = resolve(project, column.ref)
        except HarnessError as error:
            step.add(_error("V8/metric", f"{where}: {error}", HINT_METRIC, column.contract))
            continue
        for fixture in metric.fixtures:
            try:
                case = check_fixture(project, column, metric, fixture)
            except HarnessError as error:
                step.add(_error("V8/metric", f"{where}: {error}", HINT_METRIC, column.contract))
                break
            _record(step, case, where, metric)
        tested.setdefault(metric.ref, metric)
    _bindings(step, project, config, manifest, list(tested.values()))
    return step


def _record(step: StepResult, case: CaseCheck, where: str, metric: ResolvedMetric) -> None:
    if case.note:
        step.notes.append(f"{metric.ref} {case.case}: {case.note}.")
    elif not case.passed:
        message = (
            f"{where} on the fixture `{case.case}` of {metric.ref}: the mart gives "
            f"{case.actual}, the metric {case.expected}."
        )
        step.add(_error("V8/fixture", message, HINT_FIXTURE, case.column.contract))


def _bindings(
    step: StepResult,
    project: Project,
    config: ProjectConfig,
    manifest: Artifact,
    metrics: list[ResolvedMetric],
) -> None:
    if not metrics:
        return
    names = list(config.bindings.semantic.default)
    paths = {metric.ref: metric.path for metric in metrics}
    first = metrics[0].path
    work = project.root / "build" / "verify" / str(manifest.data.get("id")) / "semantic"
    while names:
        try:
            report = test_metrics(project, metrics, names, Path(work))
        except BindingNotInstalledError as error:
            if error.name not in names:
                raise
            names.remove(error.name)
            message = f"{error} V8 compared nothing through it."
            step.add(_error("V8/binding", message, HINT_BINDING, first, "warning"))
            continue
        except InfrastructureError:
            raise
        except HarnessError as error:
            step.add(_error("V8/metric", str(error), HINT_METRIC, first))
            return
        break
    else:
        message = "No semantic binding could run, so no metric went through a binding."
        step.add(_error("V8/binding", message, HINT_BINDING, first))
        return
    for case in report.cases:
        for problem in case.problems:
            message = f"{case.metric} {case.case} through `{case.binding}`: {problem}"
            step.add(_error("V8/binding", message, HINT_BINDING, paths.get(case.metric, first)))
    for item in report.disagreements:
        message = (
            f"{item.metric} {item.case}: `{item.bindings[0]}` and `{item.bindings[1]}` differ: "
            f"{'; '.join(item.problems)}"
        )
        step.add(_error("V8/binding", message, HINT_BINDING, paths.get(item.metric, first)))
    step.notes.append(f"Metrics run through {', '.join(names)}.")


def _error(
    rule: str, message: str, hint: str, location: str, severity: Severity = "error"
) -> Finding:
    return Finding(rule=rule, severity=severity, message=message, hint=hint, location=location)
