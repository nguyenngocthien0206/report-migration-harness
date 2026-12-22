"""Rules that `harness lint` already checks (V2): the plugin passes its findings on."""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.artifacts.knowledge import Rule
from harness.core.standards.registry import Context, Hit, rule

WRAPPED = (
    "CON-001",
    "CON-009",
    "CON-011",
    "ING-001",
    "ING-004",
    "NEU-001",
    "NEU-002",
    "PCK-001",
    "PCK-002",
    "PRD-001",
    "PRD-002",
    "PRD-003",
    "TRF-001",
)


def from_lint(context: Context, rule_id: str) -> Iterator[Hit]:
    """Return the findings of `lint` for one rule, with the detail as message value."""
    for finding in context.lint.get(rule_id, ()):
        yield Hit(finding.location, {"detail": finding.message}, hint=finding.hint)


def _passing(rule_id: str) -> None:
    @rule(rule_id)
    def plugin(context: Context, item: Rule) -> Iterator[Hit]:
        return from_lint(context, item.id)


for _rule_id in WRAPPED:
    _passing(_rule_id)
