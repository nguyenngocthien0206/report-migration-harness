"""Rule plugins registered with `@rule("ID")`, and where the other rules of SPEC 14 are checked."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import import_module
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.lint.findings import show_path
from harness.core.loading import DataPath
from harness.core.project import Artifact, Project
from harness.errors import ConfigError
from harness.interfaces import Finding, Severity

ENTRY_POINTS = "harness.standards"

# Checked by another command, which reports the same rule id.
ELSEWHERE: Mapping[str, str] = {
    "CON-012": "harness guard",
    "NEU-003": "ci.yml lint-imports",
    "PCK-003": "harness guard",
    "SEC-003": "pytest",
    "SGN-001": "harness signoff check",
    "SGN-002": "harness signoff check",
    "SGN-003": "harness signoff check",
    "SGN-004": "harness signoff check",
}

# Needs an engine or a format that a later problem builds; that problem writes the plugin.
OWNED_BY: Mapping[str, str] = {
    "DLV-001": "deliveries",
    "GOV-001": "access-and-privacy",
    "LGC-001": "legacy-oracle",
    "LGC-002": "legacy-oracle",
    "LGC-003": "excel-logic-extraction",
    "NEU-004": "docs-and-ci",
    "PAR-004": "parity",
    "PHY-001": "platform-rendering",
    "PRS-001": "excel-logic-extraction",
    "PRV-001": "access-and-privacy",
    "RDM-001": "reference-data",
    "REC-001": "reconciliation",
    "REC-003": "reconciliation",
    "RPT-002": "report-layer",
    "SEC-001": "agent-runtime",
    "TRF-006": "modeling-patterns",
    "TRF-007": "modeling-patterns",
}

# SPEC 14 counts four NAM ids for three checks (Q-054).
RESERVED: frozenset[str] = frozenset({"NAM-002"})


@dataclass(frozen=True, slots=True)
class Hit:
    """One violation found by a plugin. `values` fill the message and fix hint of the rule."""

    location: str
    values: Mapping[str, object] = field(default_factory=dict)
    target: str = ""
    severity: Severity | None = None
    hint: str = ""


@dataclass(frozen=True)
class Context:
    """What a plugin may read: the project, the day of the check and the findings of `lint`."""

    project: Project
    today: date
    env: Mapping[str, str]
    lint: Mapping[str, tuple[Finding, ...]]

    @property
    def root(self) -> Path:
        """Return the project folder."""
        return self.project.root


type Plugin = Callable[[Context, Rule], Iterable[Hit]]

PLUGINS: dict[str, Plugin] = {}


def rule(rule_id: str) -> Callable[[Plugin], Plugin]:
    """Register a plugin for one rule id."""

    def register(plugin: Plugin) -> Plugin:
        if rule_id in PLUGINS:
            raise ValueError(f"{rule_id} has two plugins")
        PLUGINS[rule_id] = plugin
        return plugin

    return register


@cache
def plugins() -> Mapping[str, Plugin]:
    """Return the built-in plugins and those of installed packages (entry points)."""
    import_module("harness.core.standards.rules")
    found = dict(PLUGINS)
    for point in entry_points(group=ENTRY_POINTS):
        if point.name in found:
            raise ConfigError(f"Entry point {point.value} redefines the plugin of {point.name}.")
        found[point.name] = point.load()
    return found


def at(artifact: Artifact, path: DataPath = ()) -> str:
    """Return `file:line` of one value of an artifact, or the file."""
    line = artifact.document.line(path) if artifact.document and path != () else None
    if line is None and artifact.document is not None and path:
        line = _nearest(artifact, path)
    return f"{artifact.path}:{line}" if line else artifact.path


def _nearest(artifact: Artifact, path: DataPath) -> int | None:
    """The line of the closest parent that has one, for a value that is missing."""
    if artifact.document is None:
        return None
    for end in range(len(path) - 1, 0, -1):
        line = artifact.document.line(path[:end])
        if line is not None:
            return line
    return None


def where(path: DataPath) -> str:
    """Write a data path for a message."""
    return show_path(path)


def mapping(value: Any) -> dict[str, Any]:
    """Return a value that is a mapping, or an empty one."""
    return value if isinstance(value, dict) else {}


def items(rule: Rule, name: str) -> list[Any]:
    """Return a list parameter of a rule, or an empty list."""
    value = rule.params.get(name)
    return value if isinstance(value, list) else []


def number(rule: Rule, name: str, default: int) -> int:
    """Return an integer parameter of a rule."""
    value = rule.params.get(name, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def text(value: Any) -> str:
    """Return a value that is text, or an empty string."""
    return value.strip() if isinstance(value, str) else ""
