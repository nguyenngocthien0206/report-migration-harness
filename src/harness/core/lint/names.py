"""The names each kind of reference may point to."""

from __future__ import annotations

import functools
from collections.abc import Callable

from harness.core.project import Project
from harness.core.registry import discover_bindings

# Drafts from discovery carry this level until somebody classifies the column (SPEC 13).
UNCLASSIFIED = "unclassified"


@functools.cache
def binding_names(layer: str) -> frozenset[str]:
    """Return the registered bindings of a layer."""
    return frozenset(info.name for info in discover_bindings(layer))


# What a reference points to -> the names that exist.
NAMES: dict[str, Callable[[Project], set[str]]] = {
    "access policy": lambda project: project.values("access_policy", "policies.*.id"),
    "classification": lambda project: {
        UNCLASSIFIED,
        *project.values("classification_policy", "levels.*.name"),
    },
    "connection": lambda project: project.values("config", "connections.@"),
    "contract": lambda project: project.ids("contract"),
    "delivery": lambda project: project.ids("delivery"),
    "distribution entry": lambda project: project.values("manifest", "distribution.*.id"),
    "enabled platform": lambda project: project.values("config", "platforms.enabled.*"),
    "environment": lambda project: project.values("config", "environments.@"),
    "ingestion spec": lambda project: project.ids("ingest"),
    "metric": lambda project: project.metrics,
    "migration": lambda project: project.ids("manifest"),
    "monitor": lambda project: project.ids("monitor"),
    "output port": lambda project: project.ports,
    "pack": lambda project: project.folders("pack"),
    "pack in harness.yaml": lambda project: project.values("config", "packs.*.name"),
    "parity profile": lambda project: project.provided("parity_profiles"),
    "pipeline": lambda project: project.ids("pipeline"),
    "platform": lambda project: project.folders("platform_profile"),
    "product": lambda project: project.ids("product"),
    "purpose": lambda project: project.values("purposes_policy", "purposes.*.id"),
    "reconciliation": lambda project: project.recons,
    "report": lambda project: project.ids("report"),
    "retention class": lambda project: project.values("retention_policy", "classes.*.class"),
    "rule": lambda project: project.values("rules", "rules.*.id") | _core_rules(),
    "transform": lambda project: project.ids("transform"),
}
CONTRACT_KINDS = {
    f"{kind} contract": kind for kind in ("sys", "land", "in", "legacy", "mart", "ref")
}


def _core_rules() -> set[str]:
    """Rule ids of the core layer, shipped with the harness (SPEC 14)."""
    from harness.core.standards.catalog import core_rules

    return set(core_rules())


def names_of(project: Project, target: str) -> set[str]:
    """Return the names a target allows. `a|b` allows both, `binding:<layer>` a layer."""
    found: set[str] = set()
    for part in target.split("|"):
        if part.startswith("binding:"):
            found |= binding_names(part.removeprefix("binding:"))
        elif part in CONTRACT_KINDS:
            prefix = f"{CONTRACT_KINDS[part]}."
            found |= {name for name in project.ids("contract") if name.startswith(prefix)}
        else:
            found |= NAMES[part](project)
    return found


def describe(target: str) -> str:
    """Return the target as words for a message."""
    words = []
    for part in target.split("|"):
        layer = part.removeprefix("binding:")
        words.append(part if layer == part else f"{layer.replace('_', ' ')} binding")
    return " or ".join(words)
