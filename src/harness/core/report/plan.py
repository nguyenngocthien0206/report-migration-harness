"""`harness plan <report>`: which report bindings can show a report, and which are not built."""

from __future__ import annotations

from dataclasses import dataclass

from harness.core.artifacts.config import ProjectConfig
from harness.core.project import Project
from harness.core.registry import discover_bindings, is_installed, load
from harness.core.report.job import compile_report
from harness.core.report.models import Results

CHECKED = "renders, numbers read back"
RENDERED = "renders files for another tool"
MISSING = "not built"


@dataclass(frozen=True, slots=True)
class ReportPlan:
    """One binding for a report. `use` is its place in `bindings.report` of harness.yaml."""

    binding: str
    use: str | None
    status: str
    reasons: tuple[str, ...] = ()


def plan_report(
    project: Project, config: ProjectConfig, report: str, platform: str | None = None
) -> list[ReportPlan]:
    """Return every known report binding, those of harness.yaml first."""
    job = compile_report(project, config, report, platform=platform)
    layer = config.bindings.report
    uses = dict.fromkeys(layer.render, "render") | dict.fromkeys(layer.default, "default")
    found = []
    for info in discover_bindings("report"):
        use = uses.get(info.name)
        if not info.implemented:
            reason = f"`{info.name}` is a stub: nobody has written the binding yet"
            found.append(ReportPlan(info.name, use, MISSING, (reason,)))
            continue
        status = CHECKED if info.target_status == "full" else RENDERED
        if not is_installed(info):
            reasons: tuple[str, ...] = (f"install the extra `{info.extra}`",)
        else:
            artifact = {"job": job, "results": Results({}, {})}
            answer = load("report", info.name)().supports(artifact, {"name": job.platform})
            reasons = tuple(text for _, text in sorted(answer.unsupported_fields.items()))
        found.append(ReportPlan(info.name, use, status, reasons))
    order = {"default": 0, "render": 1, None: 2}
    return sorted(found, key=lambda item: (order[item.use], item.binding))
