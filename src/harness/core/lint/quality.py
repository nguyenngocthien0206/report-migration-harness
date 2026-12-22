"""Quality rules of a contract that run a pack check (SPEC 11, V2; Q-059).

A rule `{type: custom, engine: harness, implementation: {check: <pack>/<id>, columns: {<check
column>: <contract column>}, params: {...}}}` runs the pack check on the contract's relation in
verify V7. Lint checks that the check exists, that `columns` maps exactly the columns the check
reads to columns of the same schema object, and that `params` sets only what the check declares.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from harness.core.lint.findings import finding
from harness.core.lint.references import RULE, among
from harness.core.loading import DataPath
from harness.core.project import Artifact, Project
from harness.interfaces import Finding

ENGINE = "harness"


def pack_check(project: Project, name: str) -> Artifact | None:
    """Return the pack check `<pack>/<id>`, or None when there is none."""
    pack, _, check_id = name.partition("/")
    if not pack or not check_id or "/" in check_id:
        return None
    return project.artifacts.get(f"packs/{pack}/checks/{check_id}.yaml")


def is_pack_rule(rule: object) -> bool:
    """Tell whether a quality rule runs a pack check."""
    return (
        isinstance(rule, Mapping) and rule.get("type") == "custom" and rule.get("engine") == ENGINE
    )


def check_quality(project: Project, contract: Artifact) -> Iterator[Finding]:
    """Yield a finding for every pack-check rule of a contract that points to nothing."""
    for index, item in enumerate(contract.data.get("schema") or []):
        if not isinstance(item, Mapping):
            continue
        columns = {
            str(prop.get("name"))
            for prop in item.get("properties") or []
            if isinstance(prop, Mapping) and prop.get("name")
        }
        base: DataPath = ("schema", index)
        yield from _rules(project, contract, base, item.get("quality"), columns)
        for number, prop in enumerate(item.get("properties") or []):
            if isinstance(prop, Mapping):
                where = (*base, "properties", number)
                yield from _rules(project, contract, where, prop.get("quality"), columns)


def _rules(
    project: Project, contract: Artifact, base: DataPath, rules: Any, columns: set[str]
) -> Iterator[Finding]:
    for number, rule in enumerate(rules if isinstance(rules, list) else []):
        if is_pack_rule(rule):
            yield from _rule(project, contract, (*base, "quality", number), rule, columns)


def _rule(
    project: Project,
    contract: Artifact,
    path: DataPath,
    rule: Mapping[str, Any],
    columns: set[str],
) -> Iterator[Finding]:
    implementation = rule.get("implementation")
    if not isinstance(implementation, Mapping) or not isinstance(implementation.get("check"), str):
        message = "A `custom` rule of engine `harness` names no pack check."
        hint = "Set `implementation: {check: <pack>/<id>, columns: {...}}` (Q-059)."
        yield finding(contract, path, RULE, message, hint)
        return
    name = implementation["check"]
    check = pack_check(project, name)
    if check is None:
        message = f"There is no pack check `{name}`."
        hint = "Name it as `<pack>/<id>`, a file `packs/<pack>/checks/<id>.yaml`."
        yield finding(contract, (*path, "implementation", "check"), RULE, message, hint)
        return
    inputs = check.data.get("inputs") or {}
    declared = next(iter(inputs.values())) if len(inputs) == 1 else {}
    mapped = implementation.get("columns")
    mapped = mapped if isinstance(mapped, Mapping) else {}
    if len(inputs) != 1 or set(mapped) != set(declared or {}):
        message = (
            f"`columns` maps {sorted(map(str, mapped))}; pack check `{name}` reads "
            f"{sorted(map(str, declared or {}))}."
        )
        hint = "Map each column the check reads to a column of this object, and nothing else."
        yield finding(contract, (*path, "implementation", "columns"), RULE, message, hint)
    for alias, column in mapped.items():
        where = (*path, "implementation", "columns", alias)
        if not isinstance(column, str):
            message = f"`{alias}` maps to {column!r}, not to a column name."
            yield finding(contract, where, RULE, message, "Name a column of this object.")
        yield from among(contract, where, column, columns, "column of this object")
    params = implementation.get("params")
    known = set(check.data.get("params") or {})
    for key in params if isinstance(params, Mapping) else {}:
        where = (*path, "implementation", "params", key)
        yield from among(contract, where, str(key), known, f"parameter of `{name}`")
