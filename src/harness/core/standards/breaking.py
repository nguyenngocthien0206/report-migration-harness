"""CON-012 (SPEC 14): a breaking contract change needs a new major version.

Like PCK-003 it compares a branch with its base, so `harness guard` checks it, after the label
downgrade: `oracle-change-approved` never approves a breaking change without a major bump.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from harness.core.layout import CONTRACT_FOLDERS, kind_of
from harness.core.packs.versions import parse_version
from harness.core.project import Project
from harness.interfaces import Finding

RULE = "CON-012"
# Consumers read these kinds; system and legacy contracts describe what exists, not a promise.
KINDS = ("land", "in", "mart", "ref")


def breaking_findings(before: Project, after: Project, changed: Sequence[str]) -> Iterator[Finding]:
    """Report each changed contract that breaks consumers without a major bump."""
    for path in changed:
        if kind_of(path) != "contract" or _kind(path) not in KINDS:
            continue
        old, new = before.artifacts.get(path), after.artifacts.get(path)
        if old is None or new is None or not old.data or not new.data:
            continue
        changes = breaking_changes(old.data, new.data)
        was, now = _major(old.data), _major(new.data)
        if not changes or (was is not None and now is not None and now > was):
            continue
        if was is None or now is None:
            yield Finding(
                rule=RULE,
                severity="error",
                message=(
                    f"Contract `{new.data.get('id')}` has breaking changes ({'; '.join(changes)}), "
                    f"and its version {new.data.get('version')} (base {old.data.get('version')}) "
                    "is not semantic, so no major bump can be proven."
                ),
                hint="Write both versions as MAJOR.MINOR.PATCH and raise the major.",
                location=path,
            )
            continue
        yield Finding(
            rule=RULE,
            severity="error",
            message=(
                f"Contract `{new.data.get('id')}` has breaking changes ({'; '.join(changes)}), "
                f"but its version {new.data.get('version')} keeps major {was} of the base "
                f"{old.data.get('version')}."
            ),
            hint=f"Raise the version to {was + 1}.0.0, or keep the change backward compatible.",
            location=path,
        )


def breaking_changes(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Return what breaks consumers: removals, new types, keys, `required` or lost `unique`."""
    found: list[str] = []
    after = _objects(new)
    for name, columns in _objects(old).items():
        if name not in after:
            found.append(f"object `{name}` removed")
            continue
        for column, was in columns.items():
            now = after[name].get(column)
            if now is None:
                found.append(f"`{name}.{column}` removed")
                continue
            if was.get("logicalType") != now.get("logicalType"):
                found.append(
                    f"`{name}.{column}` type {was.get('logicalType')} -> {now.get('logicalType')}"
                )
            if bool(was.get("primaryKey")) != bool(now.get("primaryKey")):
                found.append(f"`{name}.{column}` primary key changed")
            if bool(was.get("required")) != bool(now.get("required")):
                # Required -> optional lets consumers get nulls; optional -> required fails writers.
                found.append(
                    f"`{name}.{column}` required {bool(was.get('required'))} -> "
                    f"{bool(now.get('required'))}"
                )
            if was.get("unique") and not now.get("unique"):
                found.append(f"`{name}.{column}` is no longer unique")
        for column in sorted(set(after[name]) - set(columns)):
            if after[name][column].get("primaryKey"):
                found.append(f"`{name}.{column}` added to the primary key")
    return found


def _objects(data: dict[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    schema = data.get("schema")
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for item in schema if isinstance(schema, list) else []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            props = item.get("properties")
            found[item["name"]] = {
                str(prop["name"]): prop
                for prop in (props if isinstance(props, list) else [])
                if isinstance(prop, dict) and isinstance(prop.get("name"), str)
            }
    return found


def _kind(path: str) -> str:
    parts = path.split("/")
    return CONTRACT_FOLDERS.get(parts[2], "") if len(parts) > 3 else ""


def _major(data: dict[str, Any]) -> int | None:
    try:
        return parse_version(str(data.get("version"))).major
    except ValueError:
        return None
