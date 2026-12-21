"""Chooses an ingestion binding per platform, and says what is not supported (SPEC 10, 31)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from harness.core.artifacts.config import LayerBindings, ProjectConfig
from harness.core.artifacts.platform import IngestionSupport, PhysicalSupport, PlatformProfile
from harness.core.artifacts.transform import PhysicalDesign
from harness.core.ingestion.job import compile_job, read_spec
from harness.core.ingestion.models import Job
from harness.core.project import Project, custom_property
from harness.core.registry import discover_bindings, is_installed, load
from harness.errors import ConfigError
from harness.interfaces import BindingInfo

type Choice = Literal["native", "fallback", "none"]


@dataclass(frozen=True, slots=True)
class Considered:
    """One binding of `harness.yaml`, and why it can or cannot be used."""

    binding: str
    usable: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PhysicalItem:
    """One part of the physical design of the landing table."""

    item: str
    supported: bool
    optional: bool
    detail: str = ""


@dataclass(slots=True)
class PlatformPlan:
    """The choice for one platform."""

    platform: str
    binding: str | None = None
    choice: Choice = "none"
    fallback: str | None = None
    ready: bool = False
    maturity: str = "ga"
    question: str | None = None
    requested: dict[str, Any] = field(default_factory=dict)
    considered: list[Considered] = field(default_factory=list)
    physical: list[PhysicalItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Tell whether the spec can run there."""
        physical = all(item.supported or item.optional for item in self.physical)
        return self.binding is not None and physical


def preferences(config: ProjectConfig, source_type: str, platform: str) -> list[str]:
    """Return the bindings of `harness.yaml` for a source type, best first."""
    layer: LayerBindings | None = getattr(config.bindings.ingestion, source_type, None)
    if layer is None:
        return []
    return list(layer.by_platform.get(platform, layer.default))


def read_profile(project: Project, platform: str) -> PlatformProfile:
    """Return the profile of a platform."""
    path = f"platforms/{platform}/profile.yaml"
    artifact = project.artifacts.get(path)
    if artifact is None:
        raise ConfigError(f"{path} does not exist.")
    try:
        return PlatformProfile.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not valid. Run: harness lint") from error


def choose(project: Project, config: ProjectConfig, job: Job) -> PlatformPlan:
    """Return the first binding of `harness.yaml` that supports the job on its platform."""
    platform = job.target.platform
    profile = read_profile(project, platform)
    support = profile.bindings.ingestion.get(job.source_system)
    infos = {info.name: info for info in discover_bindings("ingestion")}
    plan = PlatformPlan(platform, requested=_requested(job))
    for name in preferences(config, job.source.type, platform):
        if name not in infos:
            raise ConfigError(f"harness.yaml names the unknown ingestion binding `{name}`.")
        reasons = _reasons(job, infos[name], support, platform)
        usable = not reasons
        plan.considered.append(Considered(name, usable, tuple(reasons)))
        if not usable:
            continue
        if plan.binding is not None:
            plan.fallback = plan.fallback or name
            continue
        plan.binding = name
        plan.choice = "native" if support and support.native == name else "fallback"
        plan.ready = infos[name].implemented
        if plan.choice == "native" and support:
            plan.maturity, plan.question = support.maturity, support.question
            if support.maturity != "ga":
                plan.warnings.append(
                    f"`{name}` is marked `{support.maturity}` there ({support.question})."
                )
            if not plan.ready:
                # A binding of the harness answers for every field. Here only the profile does.
                plan.warnings.append(
                    f"The profile does not say whether `{name}` supports `load.strategy: "
                    f"{job.strategy}` and `schema_evolution`. Check it before you use it."
                )
        if not plan.ready:
            plan.warnings.append(
                f"`{name}` cannot be rendered yet. That is part of `platform-rendering`."
            )
    if support is None:
        plan.warnings.append(
            f"The profile of {platform} says nothing about `{job.source_system}` sources."
        )
    return plan


def plan_ingestion(
    project: Project, config: ProjectConfig, name: str, platform: str | None = None
) -> tuple[Job, list[PlatformPlan]]:
    """Plan a spec for one platform, or for every enabled one."""
    enabled = config.platforms.enabled
    if platform is not None and platform not in enabled:
        raise ConfigError(f"Unknown platform `{platform}`. Enabled: {', '.join(enabled)}.")
    spec = read_spec(project, name)
    contract = project.by_id("contract").get(spec.landing.contract)
    plans = []
    for current in [platform] if platform else enabled:
        job = compile_job(project, config, name, platform=current)
        plan = choose(project, config, job)
        design = custom_property(contract.data if contract else None, "harness.physical")
        if design is not None:
            support = read_profile(project, current).physical
            plan.physical = list(physical_items(PhysicalDesign.model_validate(design), support))
            if support is not None and support.maturity != "ga":
                plan.warnings.append(
                    f"The physical design is marked `{support.maturity}` there"
                    f" ({support.question})."
                )
            plan.warnings += [
                f"`{item.item}` is ignored: {item.detail}."
                for item in plan.physical
                if not item.supported and item.optional
            ]
        plans.append(plan)
    return job, plans


def _requested(job: Job) -> dict[str, Any]:
    asked: dict[str, Any] = {
        "mode": job.mode,
        "strategy": job.strategy,
        "deletes": job.deletes,
        **{f"schema_evolution.{key}": value for key, value in job.evolution.model_dump().items()},
    }
    if job.source.type == "file":
        asked["format"] = job.files.format
    if job.source.type == "api" and job.api.paging:
        asked["pagination"] = job.api.paging
    return asked


def _reasons(
    job: Job, info: BindingInfo, support: IngestionSupport | None, platform: str
) -> list[str]:
    """Return why a binding cannot be used. The binding knows best; a native one has the profile."""
    if job.source.type not in info.source_types:
        return [f"it loads {', '.join(info.source_types)} sources, not {job.source.type}"]
    if info.implemented:
        if not is_installed(info):
            return [f"it is not installed (uv sync --extra {info.extra})"]
        report = load("ingestion", info.name)().supports(
            job.model_dump(mode="json"), {"name": platform}
        )
        return [f"{key}: {why}" for key, why in sorted(report.unsupported_fields.items())]
    if support is None or support.native != info.name:
        return [f"the profile does not offer it for `{job.source_system}` sources"]
    reasons = []
    if job.mode not in support.modes:
        reasons.append(f"load.mode: `{job.mode}` is not among {', '.join(support.modes) or 'none'}")
    if job.deletes != "none" and job.deletes not in support.deletes:
        reasons.append(f"load.deletes: `{job.deletes}` is not supported")
    return reasons


def physical_items(
    design: PhysicalDesign, support: PhysicalSupport | None
) -> Iterator[PhysicalItem]:
    """Check every part of the design against the profile."""
    can = support or PhysicalSupport()
    flags: list[tuple[str, bool, str]] = []
    if design.table_format:
        flags.append(_one_of("table_format", design.table_format, can.table_formats))
    if design.file_format:
        flags.append(_one_of("file_format", design.file_format, can.file_formats))
    if design.compression:
        flags.append(_one_of("compression", design.compression, can.compressions))
    for number, part in enumerate(design.partition_by, 1):
        transform = part.transform.partition("(")[0]
        text = f"partition_by.{part.column}:{part.transform}"
        if not can.partition_transforms:
            flags.append((text, False, "the platform has no partitions"))
        elif can.max_partition_columns and number > can.max_partition_columns:
            flags.append((text, False, f"only {can.max_partition_columns} partition columns"))
        else:
            _, good, detail = _one_of(text, transform, can.partition_transforms)
            flags.append((text, good, detail))
    partitioned = bool(design.partition_by) and all(
        good for _, good, _ in flags[-len(design.partition_by) :]
    )
    if design.cluster_by:
        text = f"cluster_by.{','.join(design.cluster_by)}"
        if not can.cluster:
            flags.append((text, False, "the platform has no clustering"))
        elif can.max_cluster_columns and len(design.cluster_by) > can.max_cluster_columns:
            flags.append((text, False, f"only {can.max_cluster_columns} cluster columns"))
        elif partitioned and not can.partition_with_cluster:
            flags.append((text, False, "not together with partitions"))
        else:
            flags.append((text, True, ""))
    if design.sort_by:
        flags.append(
            (f"sort_by.{','.join(design.sort_by)}", can.sort, "" if can.sort else "no sort order")
        )
    for text, good, detail in flags:
        yield PhysicalItem(text, good, design.optional, detail)


def _one_of(item: str, value: str, known: Any) -> tuple[str, bool, str]:
    good = value in known
    return item, good, "" if good else f"supported: {', '.join(known) or 'none'}"


def as_mapping(job: Job, plans: list[PlatformPlan]) -> Mapping[str, Any]:
    """Return the plan for `--json`."""
    return {
        "spec": job.spec,
        "source_type": job.source.type,
        "source_system": job.source_system,
        "passed": all(plan.passed for plan in plans),
        "platforms": [
            {
                "platform": plan.platform,
                "binding": plan.binding,
                "choice": plan.choice,
                "fallback": plan.fallback,
                "ready": plan.ready,
                "maturity": plan.maturity,
                "question": plan.question,
                "requested": plan.requested,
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
