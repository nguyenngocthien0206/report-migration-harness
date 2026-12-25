"""PCK-003 (SPEC 14): a metric whose formula changes needs a new major version.

The rule compares a branch with its base, so `harness guard` checks it, not `harness lint`. It runs
after the label downgrade: the label `oracle-change-approved` approves oracle changes, never a
formula change without a major bump.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from harness.core.layout import kind_of
from harness.core.packs.versions import parse_version
from harness.core.project import Project
from harness.interfaces import Finding

RULE = "PCK-003"

# The fields that decide what a metric returns and how it reads. Parameter defaults feed the
# SQL, and the unit says how the number is read (VND against thousand VND). Names, descriptions,
# synonyms, owners and fixtures may change in a minor or patch version.
FORMULA = (
    "type",
    "entity",
    "measure",
    "filters",
    "numerator",
    "denominator",
    "expression",
    "window",
    "rounding",
    "time_dimension",
    "grain",
    "parameters",
    "unit",
)


def formula_findings(before: Project, after: Project, changed: Sequence[str]) -> Iterator[Finding]:
    """Report each changed metric whose formula differs from the base without a major bump."""
    for path in changed:
        if kind_of(path) != "metric":
            continue
        old, new = before.artifacts.get(path), after.artifacts.get(path)
        if old is None or new is None:
            continue
        if not isinstance(old.data, dict) or not isinstance(new.data, dict):
            continue
        fields = changed_fields(old.data, new.data)
        if not fields:
            continue
        was, now = _major(old.data), _major(new.data)
        if was is None or now is None or now > was:
            continue
        names = ", ".join(f"`{name}`" for name in fields)
        yield Finding(
            rule=RULE,
            severity="error",
            message=(
                f"The formula of metric `{new.data.get('id')}` changed ({names}), but its "
                f"version {new.data.get('version')} keeps major {was} of the base "
                f"{old.data.get('version')}."
            ),
            hint=f"Raise the version to {was + 1}.0.0, or undo the change.",
            location=path,
        )


def changed_fields(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Return the formula fields whose values differ, in the order of `FORMULA`.

    A metric that names its currency for the first time returns what it returned before, unless it
    converts its amounts too.
    """
    found = [name for name in FORMULA if old.get(name) != new.get(name)]
    was, now = old.get("currency"), new.get("currency")
    converts = isinstance(now, dict) and now.get("convert") is not None
    if was != now and (was is not None or converts):
        found.append("currency")
    return found


def _major(data: dict[str, Any]) -> int | None:
    try:
        return parse_version(str(data.get("version"))).major
    except ValueError:
        return None
