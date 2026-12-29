"""V5 render + build, V5b binding equivalence and V6 schema conformance (SPEC 11).

A transform whose SELECT does not give its contract's columns cannot be built (the binding casts
every column), so V5 leaves it out, with the transforms that read it, and fails; V6 reports the
columns. A SELECT that the engine refuses (an unknown column, a failing cast) is a V5 finding
with the engine's message, not an infrastructure error: it is the usual mistake in canonical SQL.
"""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from harness.core.agent.engine import without_values
from harness.core.artifacts.config import ProjectConfig
from harness.core.planner import read_profile
from harness.core.project import Project, files_of
from harness.core.refdata.data import refdata_named
from harness.core.reference import PLATFORM, relation
from harness.core.registry import load, require
from harness.core.transform.builds import build_finished, build_started
from harness.core.transform.graph import build_order, levels
from harness.core.transform.job import compile_job
from harness.core.transform.models import TransformJob
from harness.core.transform.plan import as_artifacts, built_twice, plan_transform, reasons_against
from harness.core.transform.run import TypeProblem, check_output, type_problems
from harness.core.transform.schemas import Prefixes
from harness.core.verify.evidence import tree_hash
from harness.core.verify.sandbox import columns_of, differences, refused
from harness.core.verify.steps import StepResult
from harness.errors import InfrastructureError
from harness.interfaces import ExecContext, Finding

ENV = "dev"
SQL_HINT = (
    "Check the column names against the input contracts and the casts against the data, then "
    "run `harness transform build` on the transform to see more."
)


@dataclass(slots=True)
class Built:
    """What one transform binding built in the sandbox."""

    binding: str
    out: Path
    jobs: dict[str, TransformJob] = field(default_factory=dict)
    built: list[str] = field(default_factory=list)
    left_out: dict[str, str] = field(default_factory=dict)
    problems: dict[str, list[TypeProblem]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    failure: str | None = None
    digest: str = ""
    seconds: float = 0.0  # spent in the binding, for the budget of V11


def build(
    project: Project,
    config: ProjectConfig,
    ids: list[str],
    binding: str,
    prefixes: Prefixes,
    migration: str,
    run_at: datetime,
) -> Built:
    """Render and build the transforms with one binding into the sandbox, level by level.

    Every binding of a run gets the same `run_at`, so their histories are comparable (V5b).
    """
    require("transform", binding)
    root = project.root
    out = root / "build" / "verify" / migration / binding
    done = Built(binding, out)
    if not ids:
        return done  # V5 fails: nothing to build
    order = build_order(project, ids)
    profile = read_profile(project, PLATFORM)
    profile_jobs = []
    for name in order:
        job = compile_job(project, config, name, ENV, binding=binding, prefix=prefixes)
        reasons = reasons_against(project, config, name, binding, profile)
        if reasons:
            done.failure = f"{name}: `{binding}` cannot build it: {'; '.join(reasons)}"
            return done
        (plan,) = plan_transform(project, config, name, PLATFORM)
        if not plan.passed:
            item = next(p for p in plan.physical if not (p.supported or p.optional))
            done.failure = f"{name}: `physical.{item.item}` is not possible: {item.detail}."
            return done
        done.jobs[name] = job
        profile_jobs.append(job)
    if twice := built_twice(profile_jobs):
        done.failure = twice
        return done
    tool = load("transform", binding)()
    shutil.rmtree(out, ignore_errors=True)
    tool.render(as_artifacts(profile_jobs), {"name": PLATFORM}, out)
    if problems := tool.validate(out):
        done.failure = f"{out.relative_to(root)}: {problems[0].message}"
        return done
    done.digest = tree_hash(out)  # before a run writes logs and targets next to the render
    for level in levels(project, order):
        batch = []
        for name in level:
            job = done.jobs[name]
            parents = [i.transform for i in job.inputs if i.transform in done.left_out]
            if parents:
                done.left_out[name] = f"it reads `{parents[0]}`, which was not built"
                continue
            try:
                found = type_problems(project, job, root)
            except InfrastructureError as error:
                if not refused(error):
                    raise
                done.errors[name] = without_values(str(error))
                done.left_out[name] = "the engine refuses its SELECT"
                continue
            if found:
                done.problems[name] = found
                done.left_out[name] = "its SELECT does not give the contract's columns (V6)"
                continue
            batch.append(name)
        if not batch:
            continue
        context = ExecContext(
            env=ENV,
            sandbox=prefixes.outputs,
            root=root,
            select=tuple(batch),
            full_refresh=True,
            run_at=run_at,
        )
        written = [done.jobs[name] for name in batch]
        build_started(project, written, done.jobs)
        start = time.monotonic()
        try:
            result = tool.execute(out, context)
        except InfrastructureError as error:
            if not refused(error):
                raise
            done.failure = f"{', '.join(batch)}: `{binding}` failed: {without_values(str(error))}"
            return done
        finally:
            done.seconds += time.monotonic() - start
        if not result.success:
            detail = "; ".join(item.message for item in result.findings) or "no detail"
            done.failure = f"{', '.join(batch)}: `{binding}` failed: {without_values(detail)}"
            return done
        build_finished(project, written, done.jobs, full_refresh=True)
        done.built += batch
    return done


def build_step(project: Project, built: Built) -> StepResult:
    """V5 from what the selected binding built: every transform of the migration must be built."""
    step = StepResult("V5")
    if not built.jobs and not built.failure:
        message = "The manifest lists no transform, so nothing was built."
        return step.add(_error("V5/build", message, "List the transforms under `transforms`."))
    step.notes.append(f"Rendered with `{built.binding}` in {built.out.relative_to(project.root)}.")
    if built.failure:
        step.add(_error("V5/build", built.failure, SQL_HINT))
    for name, reason in sorted(built.left_out.items()):
        file = _sql_file(project, name)
        if name in built.errors:
            message, hint = f"`{name}` was not built: {built.errors[name]}", SQL_HINT
        elif name in built.problems:
            message = f"`{name}` was not built: {reason}."
            hint = f"V6 lists the columns of {file} that differ from the contract."
        else:
            message, hint = f"`{name}` was not built: {reason}.", "Fix the transform it reads."
        step.add(
            Finding(rule="V5/build", severity="error", message=message, hint=hint, location=file)
        )
    return step


def equivalence_step(project: Project, first: Built, second: Built | None) -> StepResult:
    """V5b: the other full binding builds the same relations, row for row."""
    step = StepResult("V5b")
    if second is None:
        message = "Only one full transform binding is installed, so nothing was compared."
        hint = "Install a second full transform binding (SPEC 11, NEU-004), such as `--extra dbt`."
        return step.add(
            Finding(
                rule="V5b/bindings", severity="warning", message=message, hint=hint, location=""
            )
        )
    if second.failure:
        step.add(_error("V5b/build", second.failure, "Run `harness transform build --binding`."))
        return step
    for name in sorted(set(second.built) - set(first.built)):
        message = f"`{name}` was built by `{second.binding}` but not by `{first.binding}`."
        step.add(_error("V5b/equivalence", message, "Compare both renders under build/verify."))
    for name in sorted(set(first.left_out) & set(second.left_out)):
        message = f"`{name}` was not compared: neither binding built it (see V5)."
        step.add(
            Finding(
                rule="V5b/equivalence",
                severity="warning",
                message=message,
                hint="Fix V5 first.",
                location=_sql_file(project, name),
            )
        )
    for name in first.built:
        if name not in second.built:
            message = f"`{name}` was built by `{first.binding}` but not by `{second.binding}`."
            step.add(_error("V5b/equivalence", message, "Compare both renders under build/verify."))
            continue
        a, b = first.jobs[name], second.jobs[name]
        columns = [column.name for column in a.columns]
        left, right = relation(a.schema_name, a.name), relation(b.schema_name, b.name)
        missing, extra = differences(project.root, a.database, left, right, columns)
        if missing or extra:
            step.add(
                Finding(
                    rule="V5b/equivalence",
                    severity="error",
                    message=f"`{name}` ({a.name}): `{second.binding}` builds {extra} rows that "
                    f"`{first.binding}` does not, and misses {missing} of its rows.",
                    hint=f"Both bindings must build identical rows; compare their renders of "
                    f"{a.name} under build/verify.",
                    location=_sql_file(project, name),
                )
            )
    return step


def schema_step(project: Project, built: Built) -> StepResult:
    """V6: every relation against its contract, through the connector, whatever built it."""
    step = StepResult("V6")
    for name, problems in sorted(built.problems.items()):
        file = _sql_file(project, name)
        for problem in problems:
            step.add(
                Finding(
                    rule="V6/schema",
                    severity="error",
                    message=f"{name}: {problem.message}",
                    hint=f"Make the SELECT of {file} give `{problem.column}` as the contract "
                    "says (add, rename or cast it), or change the contract.",
                    location=file,
                )
            )
    for name in built.built:
        job = built.jobs[name]
        if not columns_of(project.root, job.database, job.schema_name, job.name):
            step.add(_error("V6/schema", f"{job.relation} does not exist.", "Run verify again."))
            continue
        _, checks = check_output(job, project.root)
        for check in checks:
            if not check.passed:
                step.add(
                    Finding(
                        rule="V6/schema",
                        severity="error",
                        message=f"{name} ({job.relation}): {check.check} {check.detail}".strip(),
                        hint=f"Compare {_sql_file(project, name)} with contract `{job.contract}`.",
                        location=_sql_file(project, name),
                    )
                )
    return step


def _sql_file(project: Project, transform_id: str) -> str:
    if (table := refdata_named(project, transform_id)) is not None:
        files = files_of(table.data, "data_file", table.folder)
        return files[0] if files else table.path
    spec = project.by_id("transform").get(transform_id)
    if spec is None:
        return transform_id
    files = files_of(spec.data, "sql", spec.folder)
    return files[0] if files else spec.path


def _error(rule: str, message: str, hint: str) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location="")
