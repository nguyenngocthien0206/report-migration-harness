"""Planning and rendering: which binding takes a neutral spec, and what it writes."""

from __future__ import annotations

import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.ingestion.job import compile_job as compile_ingestion
from harness.core.planner import as_mapping as ingestion_mapping
from harness.core.planner import plan_ingestion
from harness.core.reference import PLATFORM
from harness.core.registry import load
from harness.core.report.plan import plan_report
from harness.core.report.run import Reports
from harness.core.report.run import render as render_report
from harness.core.semantic.metrics import resolve
from harness.core.semantic.run import render_metric
from harness.core.transform.job import compile_job as compile_transform
from harness.core.transform.plan import as_artifacts, as_mapping, bindings_of, plan_transform
from harness.core.transform.schemas import default_binding
from harness.errors import CheckFailedError, ConfigError

ARTIFACTS = "an ingestion spec (`ing.`), a transform (`tr.`), a report (`rpt.`) or a metric ref"


@tool()
def plan(call: Call, artifact: str, platform: str | None = None) -> dict[str, Any]:
    """Show which binding would build a spec on each platform, and what is not supported there.

    `artifact` is the id of an ingestion spec, a transform or a report.
    """
    if artifact.startswith("tr."):
        plans = plan_transform(call.project, call.config, artifact, platform)
        return dict(as_mapping(artifact, plans))
    if artifact.startswith("rpt."):
        found = plan_report(call.project, call.config, artifact, platform)
        return {"report": artifact, "bindings": [asdict(item) for item in found]}
    if artifact.startswith("ing."):
        job, choices = plan_ingestion(call.project, call.config, artifact, platform)
        return dict(ingestion_mapping(job, choices))
    raise ConfigError(f"`{artifact}` cannot be planned. Give {ARTIFACTS}.")


@tool(writes=True)
def render(call: Call, artifact: str, binding: str | None = None) -> dict[str, Any]:
    """Render a spec for the reference engine into `build/`, to look at. Nothing is run.

    `artifact` is an id as in `plan`, or a metric such as `retail-ecommerce/net_revenue@1`. Never
    edit what is in `build/`: change the spec and render again.
    """
    base = call.root / "build" / "agent"
    if artifact.startswith("tr."):
        used = _known(binding or default_binding(call.config, PLATFORM), _transform_bindings(call))
        out = _empty(base, "transform", used, artifact)
        job = compile_transform(call.project, call.config, artifact, call.env, binding=used)
        _render(call, "transform", used, as_artifacts([job]), out)
    elif artifact.startswith("ing."):
        _, (choice,) = plan_ingestion(call.project, call.config, artifact, PLATFORM)
        used = binding or choice.binding or ""
        _known(used, [item.binding for item in choice.considered if item.usable])
        out = _empty(base, "ingestion", used, artifact)
        landing = compile_ingestion(call.project, call.config, artifact, call.env, binding=used)
        _render(call, "ingestion", used, landing.model_dump(mode="json"), out)
    elif artifact.startswith("rpt."):
        layer = call.config.bindings.report
        used = _known(binding or next(iter(layer.default), ""), [*layer.default, *layer.render])
        out = _empty(base, "report", used, artifact)
        report, results = Reports(call.project, call.config, call.env).get(artifact)
        render_report(call.root, report, results, used, out)
    elif "/" in artifact:
        names = call.config.bindings.semantic
        used = _known(binding or next(iter(names.default), ""), [*names.default, *names.export])
        metric = resolve(call.project, artifact)
        out = _empty(base, "semantic", used, f"{metric.pack}__{metric.metric.id}")
        render_metric(call.project, metric, used, out)
    else:
        raise ConfigError(f"`{artifact}` cannot be rendered. Give {ARTIFACTS}.")
    return {
        "artifact": artifact,
        "binding": used,
        "folder": out.relative_to(call.root).as_posix(),
        "files": sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()),
    }


def _transform_bindings(call: Call) -> list[str]:
    return bindings_of(call.config, PLATFORM)


def _known(name: str, names: list[str]) -> str:
    if name not in names:
        raise ConfigError(f"No binding `{name}` here. Known: {', '.join(names) or 'none'}.")
    return name


def _empty(base: Path, layer: str, binding: str, name: str) -> Path:
    """Return the folder of one rendering, without what an earlier one left."""
    out = base / layer / binding / name.replace("/", "__")
    if not out.resolve().is_relative_to(base.resolve()):
        raise ConfigError(f"`{name}` is no name of an artifact.")
    shutil.rmtree(out, ignore_errors=True)
    return out


def _render(call: Call, layer: str, binding: str, artifact: Any, out: Path) -> None:
    tool_ = load(layer, binding)()
    tool_.render(artifact, {"name": PLATFORM}, out)
    if problems := tool_.validate(out):
        raise CheckFailedError(f"{out.relative_to(call.root)}: {problems[0].message}")
