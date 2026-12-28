"""The items of a workbook bundle that need a presentation disposition (SPEC 39, Q-066).

A reference is `workbook:<slug>/<path>`, as in `docs/examples/migration.yaml`:
- `formulas[i]`
- `pivots/<name>/values[i]`, `filters[i]`, `calculated_fields[i]`, `calculated_items[i]`, `layout`
- `power_query/<name>/steps[i]`, for every step that transforms the data
- `vba/modules/<module>/operations[i]`, or `vba` when VBA is there and nobody exported it
- `charts[i]`

A result column of the legacy object is `object:result_sets[i]/columns/<name>` (Q-071).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PREFIX = "workbook:"
OBJECT = "object:"
PIVOT_LISTS = ("values", "filters", "calculated_fields", "calculated_items")
LOGIC_FLAGS = {"business_logic_candidate", "hidden_reference_data"}


def _list(data: Mapping[str, Any], key: str) -> list[Any]:
    value = data.get(key)
    return value if isinstance(value, list) else []


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def items_of(slug: str, bundle: Mapping[str, Any]) -> list[str]:
    """Return the references of every item of the bundle, in bundle order."""
    base = f"{PREFIX}{slug}/"
    found = [f"{base}formulas[{at}]" for at, _ in enumerate(_list(bundle, "formulas"))]
    for pivot in map(_map, _list(bundle, "pivots")):
        name = f"{base}pivots/{pivot.get('name')}"
        for key in PIVOT_LISTS:
            found += [f"{name}/{key}[{at}]" for at, _ in enumerate(_list(pivot, key))]
        found.append(f"{name}/layout")
    for query in map(_map, _list(bundle, "power_query")):
        found += [
            f"{base}power_query/{query.get('name')}/steps[{at}]"
            for at, step in enumerate(map(_map, _list(query, "steps")))
            if step.get("transformation") is not None
        ]
    vba = _map(bundle.get("vba"))
    modules = [_map(module) for module in _list(vba, "modules")]
    if vba.get("detected") is True and not _list(vba, "exports"):
        found.append(f"{base}vba")
    for module in modules:
        found += [
            f"{base}vba/modules/{module.get('module')}/operations[{at}]"
            for at, _ in enumerate(_list(module, "operations"))
        ]
    found += [f"{base}charts[{at}]" for at, _ in enumerate(_list(bundle, "charts"))]
    return found


def column_items(bundle: Mapping[str, Any], manifest: Mapping[str, Any]) -> list[str]:
    """Return the result columns of the legacy object that parity does not use (SPEC 39, Q-071).

    Before the parity block is there, nobody knows which columns those are.
    """
    parity = _map(manifest.get("parity"))
    if not parity:
        return []
    used = {name for key in ("keys", "measures", "attributes") for name in _map(parity.get(key))}
    compared = _map(manifest.get("legacy")).get("dataset", 0)
    return [
        f"{OBJECT}result_sets[{at}]/columns/{column.get('name')}"
        for at, result in enumerate(map(_map, _list(bundle, "result_sets")))
        for column in map(_map, _list(result, "columns"))
        if at != compared or column.get("name") not in used
    ]


def logic_items(bundle: Mapping[str, Any]) -> int:
    """Count the items that hold business logic, for the complexity of the export (SPEC 6.1)."""
    count = sum(
        1
        for pattern in map(_map, _list(bundle, "formulas"))
        if LOGIC_FLAGS & set(_list(pattern, "flags"))
    )
    for pivot in map(_map, _list(bundle, "pivots")):
        count += sum(len(_list(pivot, key)) for key in PIVOT_LISTS[1:])
    for query in map(_map, _list(bundle, "power_query")):
        count += sum(
            1
            for step in map(_map, _list(query, "steps"))
            if step.get("transformation") not in (None, "other")
        )
    vba = _map(bundle.get("vba"))
    if vba.get("detected") is True and not _list(vba, "exports"):
        count += 1
    count += sum(len(_list(_map(module), "operations")) for module in _list(vba, "modules"))
    return count
