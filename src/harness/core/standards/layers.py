"""Which definition of a rule wins: org > industry pack > core (SPEC 14).

The manifest override that SPEC 14 puts first has no format yet; waivers stand in (Q-055).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from harness.core.artifacts.knowledge import Rule, RuleFile
from harness.core.project import Project
from harness.core.standards.catalog import core_rules, source_of
from harness.core.standards.registry import ELSEWHERE, OWNED_BY, plugins
from harness.errors import ConfigError

CORE = "core"
ORG = "org"


@dataclass(frozen=True, slots=True)
class EffectiveRule:
    """The definition of a rule that applies, with the layer it comes from."""

    rule: Rule
    layer: str
    source: str

    @property
    def checked_by(self) -> str:
        """Say what checks the rule: `standards`, another command, or a later problem."""
        if self.rule.id in ELSEWHERE:
            return ELSEWHERE[self.rule.id]
        if self.rule.id in OWNED_BY:
            return f"problem:{OWNED_BY[self.rule.id]}"
        return "standards"


def rank(layer: str) -> int:
    """Return the precedence of a layer; higher wins."""
    if layer == ORG:
        return 3
    if layer.startswith("pack:"):
        return 2
    return 1


def effective_rules(project: Project) -> dict[str, EffectiveRule]:
    """Merge the core catalog with the rule files of the project.

    Raises ConfigError for a rule nobody can check, or two definitions in one layer.
    """
    chosen = {
        rule_id: EffectiveRule(item, CORE, source_of(rule_id))
        for rule_id, item in core_rules().items()
    }
    seen: dict[tuple[str, str], str] = {}
    known = {*core_rules(), *plugins()}
    pinned = _pinned(project)
    for artifact in project.of("rules"):
        try:
            rules = RuleFile.model_validate(artifact.data).rules
        except ValidationError:
            continue  # `lint` reports the file under V2/schema
        for item in rules:
            if item.id not in known:
                raise ConfigError(
                    f"{artifact.path}: rule {item.id} has no plugin. Install the package that "
                    f"provides it (entry point group `harness.standards`) or remove the rule."
                )
            pack = item.layer.removeprefix("pack:")
            if item.layer.startswith("pack:") and pinned is not None and pack not in pinned:
                raise ConfigError(
                    f"{artifact.path}: {item.id} is in layer {item.layer}, but harness.yaml "
                    f"does not pin the pack `{pack}`. Pin it or use layer org."
                )
            if (item.id, item.layer) in seen:
                raise ConfigError(
                    f"{artifact.path}: {item.id} is defined twice in layer {item.layer} "
                    f"(also in {seen[(item.id, item.layer)]})."
                )
            seen[(item.id, item.layer)] = artifact.path
            current = chosen.get(item.id)
            if current is None or rank(item.layer) > rank(current.layer):
                chosen[item.id] = EffectiveRule(item, item.layer, artifact.path)
    return dict(sorted(chosen.items()))


def _pinned(project: Project) -> set[str] | None:
    """The pack names that `harness.yaml` pins; None when the project has no config."""
    configs = project.of("config")
    if not configs:
        return None
    pins = configs[0].data.get("packs")
    return {
        str(pin["name"])
        for pin in (pins if isinstance(pins, list) else [])
        if isinstance(pin, dict) and "name" in pin
    }


def by_layer(rules: Mapping[str, EffectiveRule]) -> dict[str, list[str]]:
    """Group rule ids by their winning layer."""
    grouped: dict[str, list[str]] = {}
    for rule_id, effective in rules.items():
        grouped.setdefault(effective.layer, []).append(rule_id)
    return grouped
