"""Naming rules NAM-001, NAM-003 and NAM-004 (SPEC 14; NAM-002 is reserved, Q-054)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.loading import DataPath
from harness.core.naming import snake
from harness.core.project import Artifact
from harness.core.standards.registry import Context, Hit, items, rule
from harness.core.standards.rules.common import (
    column_target,
    contract_id,
    contracts,
    documents,
    hit,
    objects,
    properties,
)

CODE = re.compile(r"\b[A-Z]{3}\b")


def _names(context: Context, item: Rule) -> Iterator[tuple[Artifact, DataPath, str, str]]:
    """Yield artifact, path, name and waiver target of every identifier a rule names."""
    exempt = {str(kind) for kind in items(item, "exempt_kinds")}
    for contract, kind in contracts(context, item):
        if kind in exempt:
            continue
        for path, obj in objects(contract):
            if isinstance(obj.get("name"), str):
                yield contract, (*path, "name"), obj["name"], contract_id(contract)
        for path, prop, _ in properties(contract):
            if isinstance(prop.get("name"), str):
                yield contract, (*path, "name"), prop["name"], column_target(contract, prop)
    if "transform" in item.applies_to:
        for spec in documents(context, "transform"):
            output = spec.data.get("output")
            if isinstance(output, dict) and isinstance(output.get("name"), str):
                yield spec, ("output", "name"), output["name"], str(spec.data.get("id"))


@rule("NAM-001")
def snake_case(context: Context, item: Rule) -> Iterator[Hit]:
    """Target identifiers are snake_case."""
    pattern = re.compile(str(item.params.get("pattern", r"^[a-z][a-z0-9_]*$")))
    for artifact, path, name, target in _names(context, item):
        if not pattern.match(name):
            yield hit(artifact, path, target, name=name, suggestion=snake(name))


@rule("NAM-003")
def suffixes(context: Context, item: Rule) -> Iterator[Hit]:
    """A column suffix promises a logical type, and `_amount` a currency."""
    table = item.params.get("suffixes", {})
    if not isinstance(table, dict):
        return
    exempt = {str(kind) for kind in items(item, "exempt_kinds")}
    for contract, kind in contracts(context, item):
        if kind in exempt:
            continue
        for path, prop, _ in properties(contract):
            name = prop.get("name")
            for suffix, wants in table.items():
                if isinstance(name, str) and name.endswith(suffix) and isinstance(wants, dict):
                    problem = _suffix_problem(prop, wants)
                    if problem:
                        yield hit(
                            contract,
                            (*path, "name"),
                            column_target(contract, prop),
                            name=name,
                            suffix=suffix,
                            type=prop.get("logicalType"),
                            problem=problem,
                        )


def _suffix_problem(prop: dict[str, Any], wants: dict[str, Any]) -> str:
    types = wants.get("logical_types")
    logical = prop.get("logicalType")
    if isinstance(types, list) and logical not in types:
        return f"has logicalType '{logical}' (expected {', '.join(map(str, types))})"
    if wants.get("description_must_mention") == "currency":
        description = str(prop.get("description") or "")
        if not (CODE.search(description) or "currency" in description.lower()):
            return "its description names no currency"
    return ""


@rule("NAM-004")
def abbreviations(context: Context, item: Rule) -> Iterator[Hit]:
    """No part of a name is a banned abbreviation."""
    banned = item.params.get("banned", {})
    if not isinstance(banned, dict):
        return
    for artifact, path, name, target in _names(context, item):
        for part in name.lower().split("_"):
            if part in banned:
                yield hit(artifact, path, target, name=name, part=part, word=banned[part])
