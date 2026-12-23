"""Chooses a transform binding per platform, and says what is not supported (SPEC 10, 31)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.platform import PlatformProfile
from harness.core.planner import Considered, PhysicalItem, physical_items, read_profile
from harness.core.project import Project
from harness.core.refdata.data import refdata_named
from harness.core.registry import discover_bindings, is_installed, load
from harness.core.transform.job import compile_job
from harness.core.transform.lookup import read_transform
from harness.core.transform.models import TransformJob
from harness.errors import ConfigError, HarnessError


@dataclass(slots=True)
class TransformPlan:
    """The choice for one platform."""

    platform: str
    binding: str | None = None
    ready: bool = False
    considered: list[Considered] = field(default_factory=list)
    physical: list[PhysicalItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Tell whether the transform can be built there."""
        physical = all(item.supported or item.optional for item in self.physical)
        return self.binding is not None and physical


def bindings_of(config: ProjectConfig, platform: str) -> list[str]:
    """Return the transform bindings of `harness.yaml` for a platform, best first."""
    layer = config.bindings.transform
    names = list(layer.by_platform.get(platform, layer.default))
    return names + [name for name in layer.verify_with if name not in names]


def plan_transform(
    project: Project, config: ProjectConfig, transform_id: str, platform: str | None = None
) -> list[TransformPlan]:
    """Plan a transform for one platform, or for every enabled one."""
    enabled = config.platforms.enabled
    if platform is not None and platform not in enabled:
        raise ConfigError(f"Unknown platform `{platform}`. Enabled: {', '.join(enabled)}.")
    physical = (
        read_transform(project, transform_id).physical
        if refdata_named(project, transform_id) is None
        else None
    )
    plans = []
    for current in [platform] if platform else enabled:
        profile = read_profile(project, current)
        plan = TransformPlan(current)
        for name in bindings_of(config, current):
            reasons, later = assess(project, config, transform_id, name, profile)
            plan.considered.append(Considered(name, not reasons, tuple(reasons)))
            if not reasons and plan.binding is None:
                plan.binding, plan.ready = name, later is None
                if later:
                    plan.warnings.append(f"{later}. That is part of `platform-rendering`.")
        if physical is not None:
            plan.physical = list(physical_items(physical, profile.physical))
            plan.warnings += [
                f"`{item.item}` is ignored: {item.detail}."
                for item in plan.physical
                if not item.supported and item.optional
            ]
        plans.append(plan)
    return plans


def reasons_against(
    project: Project, config: ProjectConfig, transform_id: str, name: str, profile: PlatformProfile
) -> list[str]:
    """Return why a binding cannot build the transform on that platform today."""
    reasons, later = assess(project, config, transform_id, name, profile)
    return reasons + ([later] if later else [])


def assess(
    project: Project, config: ProjectConfig, transform_id: str, name: str, profile: PlatformProfile
) -> tuple[list[str], str | None]:
    """Return why a binding cannot build the transform on the platform of the profile.

    The second value says what only waits for a renderer of that platform: the plan may still
    choose the binding, but nothing can be built with it yet.
    """
    infos = {info.name: info for info in discover_bindings("transform")}
    if name not in infos:
        raise ConfigError(f"harness.yaml names the unknown transform binding `{name}`.")
    info = infos[name]
    support = profile.bindings.transform.get(name)
    if support is None:
        return [f"the profile of {profile.name} does not offer it"], None
    try:
        job = compile_job(project, config, transform_id, binding=name, platform=profile.name)
    except HarnessError as error:
        return [str(error)], None
    reasons = []
    window = job.incremental
    if window is not None and window.strategy not in support.incremental_strategies:
        reasons.append(f"incremental.strategy: `{window.strategy}` is not supported there")
    if not info.implemented:
        return reasons, f"`{name}` cannot be rendered yet"
    if not is_installed(info):
        return [*reasons, f"it is not installed (uv sync --extra {info.extra})"], None
    report = load("transform", name)().supports(as_artifact(job), {"name": profile.name})
    gaps = dict(report.unsupported_fields)
    later = gaps.pop("platform", None)
    reasons += [f"{key}: {why}" for key, why in sorted(gaps.items())]
    return reasons, f"`{name}`: {later}" if later else None


def as_artifact(job: TransformJob) -> Mapping[str, Any]:
    """Return the job as the plain data bindings get."""
    return job.model_dump(mode="json")


def built_twice(jobs: Iterable[TransformJob]) -> str | None:
    """Say which two jobs write a table of one name. A name is unique in a build, whatever schema.

    Tools differ here: one overwrites the first table without a word, another refuses. So the
    harness decides before any of them runs.
    """
    seen: dict[str, str] = {}
    for job in jobs:
        first = seen.setdefault(job.name.lower(), job.id)
        if first != job.id:
            return f"`{first}` and `{job.id}` both build a table called `{job.name}`"
    return None


def as_artifacts(jobs: Iterable[TransformJob]) -> dict[str, Any]:
    """Return what bindings render: the transforms, and the reference tables they read."""
    found: dict[str, Any] = {"jobs": [], "refdata": []}
    for job in jobs:
        found["jobs" if job.rows is None else "refdata"].append(as_artifact(job))
    return found


def as_mapping(transform_id: str, plans: list[TransformPlan]) -> Mapping[str, Any]:
    """Return the plan for `--json`."""
    return {
        "transform": transform_id,
        "passed": all(plan.passed for plan in plans),
        "platforms": [
            {
                "platform": plan.platform,
                "binding": plan.binding,
                "ready": plan.ready,
                "considered": [
                    {"binding": c.binding, "usable": c.usable, "reasons": list(c.reasons)}
                    for c in plan.considered
                ],
                "physical": [
                    {
                        "item": p.item,
                        "supported": p.supported,
                        "optional": p.optional,
                        "detail": p.detail,
                    }
                    for p in plan.physical
                ],
                "warnings": plan.warnings,
            }
            for plan in plans
        ],
    }
