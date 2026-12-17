"""Hints for findings: which keys are allowed and which name was probably meant."""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from harness.core.loading import DataPath, step_into

MAX_LISTED = 12
MAX_TIES = 5


def did_you_mean(name: str, known: Iterable[str]) -> str | None:
    """Return "Did you mean" with the known names that are most like the given one."""
    matches = difflib.get_close_matches(name, sorted(known), n=MAX_TIES, cutoff=0.7)
    if not matches:
        return None
    best = difflib.SequenceMatcher(None, matches[0], name).ratio()
    ties = [item for item in matches if difflib.SequenceMatcher(None, item, name).ratio() == best]
    return f"Did you mean {' or '.join(f'`{item}`' for item in sorted(ties))}?"


def suggestion(name: str, known: Iterable[str], label: str = "Known") -> str:
    """Return "Did you mean" for a near miss, else the known names when they are few."""
    names = sorted(known)
    guess = did_you_mean(name, names)
    if guess:
        return guess
    if not names:
        return f"{label}: none yet."
    listed = ", ".join(names[:MAX_LISTED])
    more = f" and {len(names) - MAX_LISTED} more" if len(names) > MAX_LISTED else ""
    return f"{label}: {listed}{more}."


def _type_fits(node: Mapping[str, Any], instance: Any) -> bool:
    """Tell whether a variant with a fixed `type` describes the instance."""
    marker = node.get("properties", {}).get("type", {})
    if "const" not in marker or not isinstance(instance, dict):
        return True
    return bool(instance.get("type", marker.get("default")) == marker["const"])


def _condition_holds(condition: Mapping[str, Any], instance: Any) -> bool:
    checks = condition.get("properties", {})
    return isinstance(instance, dict) and all(
        instance.get(name) == check["const"] for name, check in checks.items() if "const" in check
    )


def _expand(
    root: Mapping[str, Any], node: Any, instance: Any, seen: frozenset[str] = frozenset()
) -> Iterator[Mapping[str, Any]]:
    """Yield the node and every subschema that applies to the same instance."""
    if not isinstance(node, dict):
        return
    if _type_fits(node, instance):
        yield node
    reference = node.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/") and reference not in seen:
        target: Any = root
        for part in reference.removeprefix("#/").split("/"):
            target = target.get(part, {})
        yield from _expand(root, target, instance, seen | {reference})
    for keyword in ("allOf", "anyOf", "oneOf"):
        for item in node.get(keyword, ()):
            yield from _expand(root, item, instance, seen)
    if "if" in node and _condition_holds(node["if"], instance):
        yield from _expand(root, node.get("then"), instance, seen)


def allowed_keys(schema: Mapping[str, Any], data: Any, path: DataPath) -> set[str]:
    """Return the keys a JSON Schema allows for the object at a path."""
    nodes = list(_expand(schema, schema, data))
    for part in path:
        _, instance = step_into(data, part)
        children = []
        for node in nodes:
            if isinstance(part, int):
                children.append(node.get("items"))
            elif part in node.get("properties", {}):
                children.append(node["properties"][part])
            else:
                children.append(node.get("additionalProperties"))
        nodes = [item for child in children for item in _expand(schema, child, instance)]
        data = instance
    return {key for node in nodes for key in node.get("properties", {})}
