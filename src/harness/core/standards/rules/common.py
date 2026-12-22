"""Helpers shared by the rule plugins."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.layout import CONTRACT_FOLDERS
from harness.core.loading import DataPath
from harness.core.project import Artifact, custom_property
from harness.core.standards.registry import Context, Hit, at

PRODUCT_FOLDERS = {"legacy": "legacy", "target": "target"}


def contract_kind(artifact: Artifact) -> str:
    """Return the kind of a contract from its folder (`sys`, `land`, `in`, ...)."""
    parts = artifact.path.split("/")
    return CONTRACT_FOLDERS.get(parts[2], "") if len(parts) > 3 else ""


def contracts(context: Context, rule: Rule) -> Iterator[tuple[Artifact, str]]:
    """Yield the readable contracts whose kind the rule applies to."""
    for artifact in context.project.of("contract"):
        kind = contract_kind(artifact)
        if artifact.document is not None and f"odcs:{kind}" in rule.applies_to:
            yield artifact, kind


def products(context: Context, rule: Rule) -> Iterator[tuple[Artifact, str]]:
    """Yield the readable products whose kind the rule applies to."""
    for artifact in context.project.of("product"):
        parts = artifact.path.split("/")
        kind = PRODUCT_FOLDERS.get(parts[2], "") if len(parts) > 3 else ""
        if artifact.document is not None and f"odps:{kind}" in rule.applies_to:
            yield artifact, kind


def documents(context: Context, kind: str) -> Iterator[Artifact]:
    """Yield the readable artifacts of one kind."""
    for artifact in context.project.of(kind):
        if artifact.document is not None and artifact.data:
            yield artifact


def objects(contract: Artifact) -> Iterator[tuple[DataPath, dict[str, Any]]]:
    """Yield each schema object of a contract with its path."""
    schema = contract.data.get("schema")
    for index, item in enumerate(schema if isinstance(schema, list) else []):
        if isinstance(item, dict):
            yield ("schema", index), item


def properties(contract: Artifact) -> Iterator[tuple[DataPath, dict[str, Any], dict[str, Any]]]:
    """Yield each property of a contract with its path and its object."""
    for path, item in objects(contract):
        props = item.get("properties")
        for index, prop in enumerate(props if isinstance(props, list) else []):
            if isinstance(prop, dict):
                yield (*path, "properties", index), prop, item


def primary_key(item: dict[str, Any]) -> list[str]:
    """Return the primary key columns of a schema object, in key order."""
    props = item.get("properties")
    keyed = [
        (prop.get("primaryKeyPosition", 0), str(prop.get("name")))
        for prop in (props if isinstance(props, list) else [])
        if isinstance(prop, dict) and prop.get("primaryKey") is True
    ]
    return [name for _, name in sorted(keyed, key=lambda pair: pair[0])]


def contract_id(contract: Artifact) -> str:
    """Return the id of a contract, or its file."""
    value = contract.data.get("id")
    return value if isinstance(value, str) else contract.path


def column_target(contract: Artifact, prop: dict[str, Any]) -> str:
    """Return the waiver target of one column: `<contract id>#<column>`."""
    return f"{contract_id(contract)}#{prop.get('name')}"


def hit(artifact: Artifact, path: DataPath, target: str = "", /, **values: object) -> Hit:
    """Return a violation at one value of an artifact."""
    return Hit(at(artifact, path), values, target)


def kind_property(contract: Artifact) -> Any:
    """Return `harness.kind` of a contract."""
    return custom_property(contract.data, "harness.kind")
