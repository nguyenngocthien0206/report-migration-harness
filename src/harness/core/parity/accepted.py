"""Accepted differences of a case (SPEC 11.1 step 6): each must match a difference exactly."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from harness.core.artifacts.migration import AcceptedDifference, ParityMeasure
from harness.core.parity.hints import shown as quote
from harness.core.parity.values import Key, Value, canonical, number_of

ACCEPT_HINT = (
    "An accepted difference must match a difference of its case exactly. Fix the model instead of "
    "changing the acceptance; a human approves a new one."
)


def apply_accepted(
    case: str,
    keys: list[tuple[str, str]],
    measures: Mapping[str, ParityMeasure],
    accepted: Sequence[AcceptedDifference],
    differences: dict[Key, dict[str, tuple[Value, Value]]],
    masked: Collection[str],
) -> tuple[int, list[str]]:
    """Remove the accepted measure differences; return how many applied and what was wrong.

    `differences` maps each key to its differing columns and is changed in place.
    """
    applied, problems = 0, []
    columns = {name.lower(): rule.column for name, rule in measures.items()}
    columns |= {rule.column.lower(): rule.column for rule in measures.values()}
    for number, item in enumerate(accepted):
        if item.case != case:
            continue
        label = f"Accepted difference {number + 1} (case `{case}`, measure `{item.measure}`)"
        key = _accepted_key(keys, item.key)
        column = columns.get(item.measure.lower())
        if key is None or column is None:
            problems.append(f"{label} names a key or measure that the parity spec does not have.")
            continue
        found = differences.get(key, {}).get(column)
        if found is None:
            problems.append(f"{label} covers no difference: the values match.")
            continue
        if item.expected is not None and not (
            _same(item.expected.legacy, found[0]) and _same(item.expected.target, found[1])
        ):
            problems.append(
                f"{label} expects legacy {quote(column, item.expected.legacy, masked)} and "
                f"target {quote(column, item.expected.target, masked)}, but the values are "
                f"{quote(column, found[0], masked)} and {quote(column, found[1], masked)}."
            )
            continue
        del differences[key][column]
        applied += 1
    return applied, problems


def _accepted_key(keys: list[tuple[str, str]], given: Mapping[str, Any]) -> Key | None:
    lowered = {name.lower(): value for name, value in given.items()}
    values = []
    for legacy_name, target_name in keys:
        for name in (legacy_name.lower(), target_name.lower()):
            if name in lowered:
                values.append(canonical(lowered[name]))
                break
        else:
            return None
    return tuple(values) if len(lowered) == len(keys) else None


def _same(expected: Value, actual: Value) -> bool:
    if expected is None or actual is None:
        return expected is None and actual is None
    x, y = number_of(expected), number_of(actual)
    return x is not None and y is not None and x == y
