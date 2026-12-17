"""Checks that every name an artifact mentions exists (SPEC 11, V2)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from harness.core.lint.findings import finding
from harness.core.lint.hints import did_you_mean, suggestion
from harness.core.lint.names import describe, names_of
from harness.core.loading import DataPath
from harness.core.project import Artifact, Project, find
from harness.interfaces import Finding

RULE = "V2/reference"


@dataclass(frozen=True, slots=True)
class Ref:
    """A pattern in an artifact and what its values point to."""

    pattern: str
    target: str
    rule: str = RULE
    skip: tuple[str, ...] = ()


_HINTS = "binding_hints.@"

REFERENCES: dict[str, tuple[Ref, ...]] = {
    "access_policy": (
        Ref("policies.*.ports.*", "output port"),
        Ref("policies.*.max_classification", "classification"),
        Ref("policies.*.purposes.*", "purpose"),
    ),
    "ai_usage_policy": (
        Ref("max_unmasked_classification", "classification"),
        Ref("environments_allowed_for_agents.*", "environment"),
        Ref("mcp_tools_allowed_by_env.@", "environment"),
        Ref("retention_class", "retention class"),
    ),
    "config": (
        Ref("packs.*.name", "pack"),
        Ref("platforms.enabled.*", "platform"),
        Ref("platforms.reference_engine", "enabled platform"),
        Ref("platforms.live_credentials.*", "enabled platform"),
        Ref("secrets.binding", "binding:secrets"),
        Ref("environments.*.platform", "enabled platform"),
        Ref("environments.*.connections.*", "connection"),
        Ref("catalog.@", "binding:catalog"),
    ),
    "conformed_dimensions": (
        Ref("dimensions.*.product", "product"),
        Ref("dimensions.*.contract", "contract"),
    ),
    "delivery": (
        Ref("source.report", "report"),
        Ref("source.port", "output port"),
        Ref("replaces_distribution", "distribution entry"),
        Ref("retention", "retention class"),
        Ref(_HINTS, "binding:delivery"),
    ),
    "evidence": (
        Ref("migration", "migration"),
        Ref("platform", "platform"),
        Ref("reference_engine", "platform"),
        Ref("versions.contracts.@", "contract"),
        Ref("versions.packs.@", "pack"),
        Ref("versions.platform_profiles.@", "platform"),
    ),
    "functions": (Ref("functions.*.unsupported_on.*", "platform"),),
    "ingest": (
        Ref("source.connection", "connection"),
        Ref("source.contract", "sys contract"),
        Ref("landing.contract", "land contract"),
        Ref(_HINTS, "binding:ingestion", "ING-004"),
    ),
    "legal_holds": (Ref("holds.*.contract", "contract"),),
    "manifest": (
        Ref("legacy.system", "connection"),
        Ref("pack", "pack in harness.yaml"),
        Ref("legacy.contract", "legacy contract"),
        Ref("target.product", "product"),
        Ref("target.contract", "mart contract"),
        Ref("target.transform", "transform"),
        Ref("target.inputs.*", "contract"),
        Ref("target.platforms.*", "enabled platform"),
        Ref("performance.@", "enabled platform"),
        Ref("reconciliations.*", "reconciliation"),
        Ref("parity.profile", "parity profile"),
        Ref("distribution.*.delivery", "delivery"),
    ),
    "monitor": (
        Ref("target", "contract|output port"),
        Ref("params.metric", "metric"),
        Ref("schedule.pipeline", "pipeline"),
        Ref("routing.channels.*", "binding:alerting"),
    ),
    "pack": (Ref("depends_on.*.name", "pack"),),
    "pipeline": (Ref(_HINTS, "binding:orchestration"),),
    "platform_profile": (
        Ref("bindings.ingestion.*.native", "binding:ingestion"),
        Ref("bindings.ingestion.*.fallback", "binding:ingestion"),
        Ref("bindings.transform.@", "binding:transform"),
        Ref("bindings.orchestration.@", "binding:orchestration"),
        Ref("bindings.semantic.@", "binding:semantic"),
        Ref("query.connector", "binding:connectors"),
    ),
    "recon": (Ref("schedule.pipeline", "pipeline"),),
    "refdata": (Ref("contract", "ref contract|in contract"),),
    "report": (
        Ref("datasets.*.from", "output port", skip=("metric",)),
        Ref("datasets.*.request.metrics.*", "metric"),
        Ref("refresh.deliveries.*", "delivery"),
        Ref(_HINTS, "binding:report"),
    ),
    "residency_policy": (Ref("allowed_regions.@", "classification"),),
    "resources": (Ref("env", "environment"),),
    "signoff": (Ref("migration", "migration"),),
    "transform": (
        Ref("output.contract", "contract", "TRF-001"),
        Ref("inputs.*", "contract|transform", "TRF-001"),
        Ref("holidays_ref", "ref contract|in contract", "TRF-001"),
        Ref("physical.retention_class", "retention class"),
        Ref(_HINTS, "binding:transform"),
    ),
    "waivers": (Ref("waivers.*.rule", "rule"),),
    "wave": (Ref("migrations.*", "migration"),),
}

# Names that must be unique within one file.
UNIQUE: dict[str, tuple[str, ...]] = {
    "access_policy": ("policies.*.id",),
    "classification_policy": ("levels.*.name",),
    "functions": ("functions.*.name",),
    "manifest": ("distribution.*.id", "parity.cases.*.name", "uat.cases.*.name"),
    "pipeline": ("nodes.*.id",),
    "purposes_policy": ("purposes.*.id",),
    "report": ("datasets.*.name", "pages.*.name", "parameters.*.name"),
    "retention_policy": ("classes.*.class",),
    "rules": ("rules.*.id",),
    "waivers": ("waivers.*.id",),
}


def missing(
    project: Project, artifact: Artifact, path: DataPath, name: str, target: str, rule: str = RULE
) -> Iterator[Finding]:
    """Yield a finding when no target has this name."""
    known = names_of(project, target)
    if name not in known:
        what = describe(target)
        hint = suggestion(name, known, f"Known names ({what})")
        yield finding(artifact, path, rule, f"There is no {what} `{name}`.", hint)


def among(
    artifact: Artifact, path: DataPath, name: Any, known: set[str], what: str, rule: str = RULE
) -> Iterator[Finding]:
    """Yield a finding when a name is not in a set that belongs to this artifact."""
    if isinstance(name, str) and name not in known:
        hint = suggestion(name, known, "Known")
        yield finding(artifact, path, rule, f"There is no {what} `{name}`.", hint)


def check_references(project: Project, artifact: Artifact) -> Iterator[Finding]:
    """Yield every simple reference that points to nothing, and names used twice."""
    for ref in REFERENCES.get(artifact.kind, ()):
        for path, value in find(artifact.data, ref.pattern):
            if isinstance(value, str) and value not in ref.skip:
                yield from missing(project, artifact, path, value, ref.target, ref.rule)
    for pattern in UNIQUE.get(artifact.kind, ()):
        seen: set[str] = set()
        for path, value in find(artifact.data, pattern):
            if isinstance(value, str) and value in seen:
                yield finding(artifact, path, RULE, f"`{value}` is used twice.", "Rename one.")
            elif isinstance(value, str):
                seen.add(value)
    name = artifact.data.get("id")
    if isinstance(name, str) and artifact.kind != "metric":
        first = project.by_id(artifact.kind)[name]
        if first.path != artifact.path:
            message = f"The id `{name}` is already used in `{first.path}`."
            yield finding(artifact, ("id",), RULE, message, "Ids are unique in a project.")


def missing_file(
    project: Project, artifact: Artifact, path: DataPath, value: object, base: str, rule: str = RULE
) -> Iterator[Finding]:
    """Yield a finding when a path, read from a base folder, is not a file of the project."""
    plain = os.path.normpath(value).lstrip("/") if isinstance(value, str) and value else value
    if plain != value:
        yield finding(artifact, path, rule, f"`{value}` is not a plain path.", f"Write `{plain}`.")
    elif isinstance(value, str) and not project.has_file(f"{base}/{value}" if base else value):
        where = f"`{base}/`" if base else "the project root"
        guess = did_you_mean(value, _files_below(project, base, PurePosixPath(value).suffix))
        hint = guess or f"Paths are relative to {where}."
        yield finding(artifact, path, rule, f"File `{value}` does not exist.", hint)


def _files_below(project: Project, base: str, suffix: str) -> set[str]:
    """Return the known files of one type below a folder, relative to it."""
    prefix = f"{base}/" if base else ""
    return {
        file.removeprefix(prefix)
        for file in project.files
        if file.startswith(prefix) and file.endswith(suffix)
    }
