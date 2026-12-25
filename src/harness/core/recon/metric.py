"""Derives the L2 of a mart from the metrics that its columns name (SPEC 25.1).

The measure, the filters and the time column come from the pack metric, mapped onto the `in.*`
contract that implements its entity (`harness.columnMap`, D-054). Every filter that can drop a row
becomes a bridge item: those rows explain the difference between the input and the mart.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from harness.core.project import Artifact, Project, custom_property, find
from harness.core.semantic.conformance import COLUMN_MAP, METRIC_REF, implementers
from harness.core.semantic.metrics import ResolvedMetric, resolve
from harness.core.sql.expressions import (
    always_true,
    bind_canonical,
    column_names,
    inline_columns,
)
from harness.errors import ConfigError

TOTALS = {"sum": "sum", "count": "sum", "min": "min", "max": "max"}  # agg -> over mart rows
DATE_PARTS = ("week", "month", "quarter", "year")


class NotDerivable(Exception):
    """Why a recon has to be written by hand."""


@dataclass(frozen=True, slots=True)
class Measured:
    """A metric column of a mart, with its metric mapped onto the input contract."""

    column: str
    metric: ResolvedMetric
    source: str
    expression: str
    filters: tuple[tuple[str, str], ...]  # name of the column it tests, and the condition
    time: str
    mapping: Mapping[str, str]


def metric_refs(contract: Mapping[str, Any]) -> dict[str, str]:
    """Return the metric of each column that names one."""
    return {
        str(column.get("name")): ref
        for _, column in find(contract, "schema.*.properties.*")
        if isinstance(ref := custom_property(column, METRIC_REF), str)
    }


def l2_spec(project: Project, name: str, contract: Artifact) -> dict[str, Any]:
    """Return the L2 of a mart as data, or raise `NotDerivable`."""
    contract_id = str(contract.data["id"])
    builders = [
        item
        for item in project.of("transform")
        if (item.data.get("output") or {}).get("contract") == contract_id
    ]
    if len(builders) != 1:
        raise NotDerivable(f"{len(builders)} transforms build `{contract_id}`, not one.")
    spec = builders[0].data
    try:
        measured = [
            _measured(project, str(spec["id"]), column, ref)
            for column, ref in metric_refs(contract.data).items()
        ]
    except ConfigError as error:
        raise NotDerivable(str(error)) from error
    first = measured[0]
    for other in measured[1:]:
        if (other.source, other.filters, other.time) != (first.source, first.filters, first.time):
            raise NotDerivable(
                f"`{first.metric.ref}` and `{other.metric.ref}` have other inputs, filters or "
                "times, and one recon has one bridge."
            )
    grain, dropped = _grain(project, spec, contract.data, first)
    return {
        "id": name,
        "level": "L2",
        "description": _description(contract_id, first.source, dropped),
        "owner": str(spec.get("owner")),
        "severity": "high",
        "left": {"ref": first.source},
        "right": {"ref": contract_id},
        "grain": list(grain),
        "left_grain_expr": {key: value for key, value in grain.items() if key != value},
        "counts": True,
        "measures": [_measure(item, dropped) for item in measured],
        "bridge": _bridge(first),
    }


def _description(contract: str, source: str, dropped: list[str]) -> str:
    over = f" over all {', '.join(dropped)}" if dropped else ""
    return f"The totals of `{source}` give the metrics of `{contract}`{over}, by the pack metric."


def _measured(project: Project, transform: str, column: str, ref: str) -> Measured:
    metric = resolve(project, ref)
    measure, kind = metric.metric.measure, metric.metric.type
    if kind != "simple" or measure is None or metric.entity is None:
        raise NotDerivable(f"`{ref}` is a {kind} metric, which does not add up over rows.")
    if metric.conversion:
        raise NotDerivable(f"`{ref}` converts currencies, and a recon reads one input per side.")
    if measure.agg not in TOTALS:
        raise NotDerivable(f"`{ref}` is a `{measure.agg}`, which does not add up over partitions.")
    found = implementers(project, metric, transform)[metric.entity.name]
    if len(found) != 1:
        listed = ", ".join(f"`{item}`" for item in found) or "no input"
        raise NotDerivable(
            f"{listed} of `{transform}` implements `{metric.pack}/{metric.entity.name}` "
            "(`harness.implementsReference`), and exactly one must."
        )
    mapping = _mapping(project, found[0])
    values: dict[str, object] = {
        name: item.default for name, item in metric.metric.parameters.items()
    }

    def mapped(expression: str) -> str:
        if missing := [item for item in column_names(expression) if item not in mapping]:
            raise NotDerivable(f"`{COLUMN_MAP}` of `{found[0]}` does not map `{missing[0]}`.")
        return inline_columns(bind_canonical(expression, values), dict(mapping), bare=True)

    # A filter that the defaults of the parameters switch off drops no row, so it is no bridge.
    conditions = [mapped(item) for item in metric.metric.filters]
    filters = tuple(
        (_first_column(item) or f"filter_{number}", item)
        for number, item in enumerate(conditions, 1)
        if not always_true(item)
    )
    return Measured(
        column,
        metric,
        found[0],
        f"{measure.agg}({mapped(str(measure.expr))})",
        filters,
        mapped(metric.time_dimension),
        mapping,
    )


def _first_column(expression: str) -> str | None:
    names = column_names(expression)
    return names[0] if names else None


def _mapping(project: Project, contract: str) -> dict[str, str]:
    """Return the canonical expression of each entity column: a column, or a constant."""
    found = custom_property(project.by_id("contract")[contract].data, COLUMN_MAP)
    if not isinstance(found, Mapping):
        raise NotDerivable(f"`{contract}` has no `{COLUMN_MAP}`.")
    mapping = {}
    for name, target in found.items():
        if isinstance(target, Mapping) and "const" in target:
            mapping[str(name)] = _literal(target["const"])
        elif isinstance(target, str):
            mapping[str(name)] = target
    return mapping


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int | float):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def _measure(item: Measured, dropped: list[str]) -> dict[str, Any]:
    agg = item.metric.metric.measure.agg if item.metric.metric.measure else "sum"
    data: dict[str, Any] = {
        "name": item.column,
        "left_expr": item.expression,
        "right_expr": f"{TOTALS[agg]}({item.column})",
    }
    rounding = item.metric.metric.rounding
    if rounding is not None:
        if dropped:
            # Each mart row adds its own rounding, and a spec cannot count the rows.
            raise NotDerivable(
                f"`{item.metric.ref}` is rounded per mart row, and the grain column "
                f"`{dropped[0]}` cannot be derived from it, so the tolerance is unknown."
            )
        half = 5 * 10.0 ** -(rounding.decimals + 1)
        data["abs_tolerance"] = int(half) if half == int(half) else round(half, 12)
        data["reason"] = f"The mart rounds to {rounding.decimals} decimals after the sum."
    return data


def _bridge(item: Measured) -> list[dict[str, Any]]:
    """One item per filter. A null passes no filter, so its row is dropped as well."""
    found: list[dict[str, Any]] = []
    for column, condition in item.filters:
        name, number = column, 2
        while name in {entry["name"] for entry in found}:
            name, number = f"{column}_{number}", number + 1
        found.append(
            {
                "name": name,
                "description": f"Rows outside the filter `{condition}` of the metric.",
                "predicate": f"not coalesce({condition}, false)",
                "expected": "reduces",
            }
        )
    return found


def _grain(
    project: Project, spec: Mapping[str, Any], contract: Mapping[str, Any], item: Measured
) -> tuple[dict[str, str], list[str]]:
    """Map the grain of the mart onto the input; return what cannot be mapped too.

    A dimension keeps the name that the entity or the input gives it. A snapshot has its period in
    the grain, so what is left holds it. It is taken when only one column has a type for it.
    """
    kinds = _kinds(contract)
    source = set(_kinds(project.by_id("contract")[item.source].data))
    grain: dict[str, str] = {}
    left = []
    for name in spec.get("grain") or []:
        if name == item.metric.time_dimension and kinds.get(name) == "date":
            grain[name] = _day(project, contract, item)
        elif name in item.mapping:
            grain[name] = item.mapping[name]
        elif name in source:
            grain[name] = name
        else:
            left.append(str(name))
    period = spec.get("snapshot_period")
    if period and item.metric.time_dimension not in grain:
        day = _day(project, contract, item)
        texts = {name: text for name in left if (text := _period(day, period, kinds.get(name)))}
        if len(texts) == 1:
            grain |= texts
            left = [name for name in left if name not in texts]
    order = [str(name) for name in spec.get("grain") or []]
    return {name: grain[name] for name in order if name in grain}, left


def _day(project: Project, contract: Mapping[str, Any], item: Measured) -> str:
    """Return the business date of a row of the input (D-047)."""
    kind = _kinds(project.by_id("contract")[item.source].data).get(item.time)
    if kind == "date":
        return item.time
    if isinstance(custom_property(contract, "harness.businessTimezone"), str):
        return f"cast(to_local({item.time}, :business_timezone) as date)"
    return f"cast({item.time} as date)"


def _period(day: str, period: str, kind: str | None) -> str | None:
    if period == "month" and kind == "string":
        return f"format_year_month({day})"
    if kind != "date":
        return None
    if period == "day":
        return day
    return f"date_trunc('{period}', {day})" if period in DATE_PARTS else None


def _kinds(contract: Mapping[str, Any]) -> dict[str, str]:
    return {
        str(column.get("name")): str(column.get("logicalType") or "string")
        for _, column in find(contract, "schema.*.properties.*")
        if isinstance(column, dict)
    }
