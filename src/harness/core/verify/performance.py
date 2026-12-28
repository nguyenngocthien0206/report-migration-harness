"""V11 performance: the run time of the migration's transforms against its budget (SPEC 11).

The budget is `performance.<platform>` of the manifest. Verify runs on the reference engine, so only
its budget is measured here; the budgets of other platforms wait for a run there.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from harness.core.project import Artifact, Project
from harness.core.verify.build import Built
from harness.core.verify.sandbox import PLATFORM, open_target, relation
from harness.core.verify.steps import StepResult
from harness.interfaces import Finding

HINT = (
    "Look for a join that multiplies rows, a filter that comes late, or a full rebuild where the "
    "contract allows an incremental one. Only a human changes the budget."
)


def over_budget(seconds: float, allowed: float) -> bool:
    """Tell whether a run took longer than allowed."""
    return seconds > allowed


def performance_step(project: Project, manifest: Artifact, built: Built) -> StepResult:
    """Measure the build of the first transform binding and one full read of the target mart."""
    step = StepResult("V11")
    budgets = manifest.data.get("performance") or {}
    budget: Mapping[str, Any] = budgets.get(PLATFORM) or {}
    others = sorted(name for name in budgets if name != PLATFORM)
    if others:
        step.notes.append(f"Not measured here: the budgets of {', '.join(others)}.")
    if budget.get("max_bytes_scanned") is not None:
        step.notes.append(f"`{PLATFORM}` reports no bytes, so `max_bytes_scanned` is not checked.")
    allowed = budget.get("max_seconds")
    if allowed is None:
        step.notes.append(f"There is no budget in seconds for `{PLATFORM}`.")
        return step
    target = str((manifest.data.get("target") or {}).get("transform") or "")
    if target not in built.built:
        return step.skip("Not run: the target transform was not built.")
    seconds = built.seconds + _read_seconds(project, built, target)
    # The time itself stays out of a green step, so that the evidence of two runs is the same.
    step.notes.append(
        f"Build with `{built.binding}` and one full read: within {allowed:g} seconds."
    )
    if over_budget(seconds, float(allowed)):
        step.notes.pop()
        message = (
            f"Building with `{built.binding}` and reading `{target}` took {seconds:.2f} seconds; "
            f"the budget is {allowed:g}."
        )
        step.add(
            Finding(
                rule="V11/seconds",
                severity="error",
                message=message,
                hint=HINT,
                location=f"{manifest.path}#performance.{PLATFORM}.max_seconds",
            )
        )
    return step


def _read_seconds(project: Project, built: Built, target: str) -> float:
    job = built.jobs[target]
    engine = open_target(project.root, job.database)
    start = time.monotonic()
    try:
        for _ in engine.stream(f"select * from {relation(job.schema_name, job.name)}"):  # noqa: S608
            pass
    finally:
        engine.close()
    return time.monotonic() - start
