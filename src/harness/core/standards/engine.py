"""`harness standards check`: every rule, with its layer and waivers (SPEC 14, step V1)."""

from __future__ import annotations

import os
import string
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from harness.core.artifacts.knowledge import Rule
from harness.core.lint import lint
from harness.core.project import Project
from harness.core.standards.layers import CORE, EffectiveRule, effective_rules
from harness.core.standards.registry import Context, Hit, plugins
from harness.core.standards.waivers import expired_findings, read_waivers, unused_finding
from harness.errors import ConfigError
from harness.interfaces import Finding


@dataclass(frozen=True, slots=True)
class StandardsFinding:
    """A finding with the layer of its rule and the waiver that hides it, if any."""

    finding: Finding
    layer: str
    waived_by: str | None = None
    target: str = ""

    @property
    def blocking(self) -> bool:
        """Tell whether the finding fails the check."""
        return self.finding.severity == "error" and self.waived_by is None


@dataclass(frozen=True, slots=True)
class StandardsReport:
    """What the standards found in one project."""

    root: Path
    today: date
    rules: Mapping[str, EffectiveRule]
    findings: tuple[StandardsFinding, ...]

    @property
    def passed(self) -> bool:
        """Tell whether no error is left once waivers apply."""
        return not any(item.blocking for item in self.findings)


def check_standards(
    root: Path,
    paths: Sequence[Path] = (),
    *,
    today: date,
    env: Mapping[str, str] | None = None,
) -> StandardsReport:
    """Run `lint` and every rule plugin, attribute layers and apply waivers."""
    root = Path(os.path.realpath(root))
    selected = _selector([_relative(root, path) for path in paths])
    # The whole project is linted and findings are kept by path, so a folder without artifacts,
    # such as `docs`, can still be checked by the rules that read it (DOC-002).
    linted = lint(root)
    project = Project.load(root)
    rules = effective_rules(project)
    found = plugins()
    grouped: dict[str, list[Finding]] = {}
    for finding in linted.findings:
        grouped.setdefault(finding.rule, []).append(finding)
    context = Context(
        project,
        today,
        os.environ if env is None else env,
        {rule: tuple(items) for rule, items in grouped.items()},
    )
    ids = _ids(project)
    results: list[StandardsFinding] = []
    for finding in linted.findings:
        if finding.rule not in found and selected(_path(finding)):
            layer = rules[finding.rule].layer if finding.rule in rules else CORE
            results.append(StandardsFinding(finding, layer, target=_target(ids, finding)))
    for rule_id, plugin in found.items():
        effective = rules.get(rule_id)
        if effective is None:
            continue
        for hit in plugin(context, effective.rule):
            finding = _finding(effective.rule, hit)
            if selected(_path(finding)):
                target = hit.target or _target(ids, finding)
                results.append(StandardsFinding(finding, effective.layer, target=target))
    results = _waive(project, rules, results, today, check_unused=not paths)
    return StandardsReport(root, today, rules, tuple(sorted(results, key=_order)))


def _waive(
    project: Project,
    rules: Mapping[str, EffectiveRule],
    results: list[StandardsFinding],
    today: date,
    *,
    check_unused: bool,
) -> list[StandardsFinding]:
    waivers = read_waivers(project)
    valid = [placed for placed in waivers if not placed.expired(today)]
    used: set[str] = set()
    waived: list[StandardsFinding] = []
    for item in results:
        match = next((p for p in valid if p.covers(item.finding.rule, item.target)), None)
        if match is not None:
            used.add(match.waiver.id)
            item = replace(item, waived_by=match.waiver.id)
        waived.append(item)

    def layer(rule: str) -> str:
        return rules[rule].layer if rule in rules else CORE

    waived.extend(
        StandardsFinding(finding, layer(finding.rule))
        for finding in expired_findings(waivers, today)
    )
    if check_unused:
        waived.extend(
            StandardsFinding(unused_finding(placed), layer(placed.waiver.rule))
            for placed in valid
            if placed.waiver.id not in used
        )
    return waived


class _Values(dict[str, object]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def fill(template: str, values: Mapping[str, object]) -> str:
    """Fill `{name}` fields; unknown fields stay as written."""
    try:
        return string.Formatter().vformat(template, (), _Values(values))
    except (ValueError, IndexError, AttributeError):
        return template


def _finding(rule: Rule, hit: Hit) -> Finding:
    return Finding(
        rule=rule.id,
        severity=hit.severity or rule.severity,
        message=fill(rule.message, hit.values),
        hint=hit.hint or fill(rule.fix_hint, hit.values),
        location=hit.location,
    )


def _ids(project: Project) -> dict[str, str]:
    """The id of each artifact by file, for waiver targets."""
    found: dict[str, str] = {}
    for path, artifact in project.artifacts.items():
        value = artifact.data.get("id")
        found[path] = value if isinstance(value, str) else path
    return found


def _target(ids: Mapping[str, str], finding: Finding) -> str:
    """The artifact id of the finding's file, else the file itself (`analysis.md`, `CODEOWNERS`)."""
    path = _path(finding)
    return ids.get(path, path)


def _path(finding: Finding) -> str:
    path, _, line = finding.location.rpartition(":")
    return path if line.isdigit() else finding.location


def _order(item: StandardsFinding) -> tuple[str, int, str, str]:
    location = item.finding.location
    path, _, line = location.rpartition(":")
    if not line.isdigit():
        path, line = location, "0"
    return path, int(line), item.finding.rule, item.finding.message


def _relative(root: Path, path: Path) -> str:
    if not path.exists():
        raise ConfigError(f"{path} does not exist.")
    real = Path(os.path.realpath(path))
    if not real.is_relative_to(root):
        raise ConfigError(f"{path} is outside the project {root}.")
    return real.relative_to(root).as_posix()


def _selector(chosen: list[str]) -> Callable[[str], bool]:
    def selected(path: str) -> bool:
        return not chosen or any(
            item in (".", path) or path.startswith(f"{item}/") for item in chosen
        )

    return selected
