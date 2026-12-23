"""The canonical SQL of a metric, generated from its definition (SPEC 15.2, D-004).

The SQL is built from a checked pack definition and then checked against the canonical catalog
(NEU-002), so the f-strings below build no query from user input.

Every metric query returns two columns: the period start of its time dimension, named after the
time dimension, and the value, named after the metric. A period without qualifying rows gives no
row. The `sql_views` binding renders this SQL; other bindings read the same definition.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harness.core.project import Project
from harness.core.semantic.metrics import ResolvedMetric
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of, render_text
from harness.errors import ConfigError

AGGREGATES = {
    "sum": "sum({})",
    "count": "count({})",
    "count_distinct": "count(distinct {})",
    "avg": "avg({})",
    "min": "min({})",
    "max": "max({})",
}
VALUE = "value"


def metric_sql(metric: ResolvedMetric) -> str:
    """The canonical SQL of one metric."""
    kind = metric.metric.type
    if kind == "simple":
        body = _simple(metric)
    elif kind == "cumulative":
        body = _cumulative(metric)
    elif kind == "ratio":
        body = _ratio(metric)
    else:
        body = _derived(metric)
    return body


def parameters(metric: ResolvedMetric) -> dict[str, tuple[str, Any]]:
    """The parameters of a metric and its parts with their defaults: name -> (type, value)."""
    found: dict[str, tuple[str, Any]] = {}
    for part in metric.parts.values():
        found |= parameters(part)
    for name, item in metric.metric.parameters.items():
        found[name] = (item.type, item.default)
    return found


def check(project: Project, metric: ResolvedMetric, sql: str) -> None:
    """Check the generated SQL against the function catalog; a failure is the metric's fault."""
    columns: dict[str, str] = {}
    for entity in metric.entities().values():
        columns |= entity.columns
    context = SqlContext(
        path=metric.path,
        layer="semantic",
        aliases=frozenset(metric.entities()),
        parameters=frozenset(parameters(metric)),
        functions=catalog_of(project),
        columns=columns,
    )
    findings = check_sql(sql, context)
    if findings:
        problems = "; ".join(f.message for f in findings[:3])
        raise ConfigError(f"{metric.path}: the metric is no canonical SQL: {problems}")


def rendered(
    project: Project,
    metric: ResolvedMetric,
    sql: str,
    platform: str,
    relations: Mapping[str, str],
) -> str:
    """Check SQL of the metric and render it for a platform, entities read from `relations`.

    Parameters take their defaults.
    """
    check(project, metric, sql)
    return render_text(project, sql, platform, relations, None, parameters(metric))


def _where(metric: ResolvedMetric) -> str:
    filters = metric.metric.filters
    return f" where {' and '.join(f'({item})' for item in filters)}" if filters else ""


def period_of(metric: ResolvedMetric) -> str:
    """The period start; a date column at day grain is its own period."""
    time = metric.time_dimension
    entity = metric.entity
    if metric.metric.grain == "day" and entity and entity.columns.get(time) == "date":
        return time
    return f"date_trunc('{metric.metric.grain}', {time})"


def _rounded(metric: ResolvedMetric, value: str) -> str:
    rounding = metric.metric.rounding
    return f"round({value}, {rounding.decimals})" if rounding else value


def base_sql(metric: ResolvedMetric) -> str:
    """One row per qualifying entity row: its period and the value of the measure."""
    measure = metric.metric.measure
    entity = metric.entity
    if measure is None or entity is None:  # the model refuses this; kept for the type checker
        raise ConfigError(f"{metric.path}: a `{metric.metric.type}` metric needs a measure.")
    time = metric.time_dimension
    return (
        f"select {period_of(metric)} as {time}, {measure.expr} as {VALUE} "  # noqa: S608
        f"from {entity.name}{_where(metric)}"
    )


def _aggregate(metric: ResolvedMetric, column: str) -> str:
    measure = metric.metric.measure
    if measure is None:  # pragma: no cover - the model refuses it
        raise ConfigError(f"{metric.path}: no measure.")
    return AGGREGATES[measure.agg].format(column)


def _simple(metric: ResolvedMetric) -> str:
    time, name = metric.time_dimension, metric.metric.id
    value = _rounded(metric, _aggregate(metric, VALUE))
    base = base_sql(metric)
    return f"select {time}, {value} as {name} from ({base}) as base group by {time}"  # noqa: S608


def _cumulative(metric: ResolvedMetric) -> str:
    """For each period with rows: the measure over every earlier row, or over the `window`."""
    time, name = metric.time_dimension, metric.metric.id
    window = metric.metric.window
    bound = (
        f" and base.{time} > date_add('{window.unit}', -{window.value}, periods.{time})"
        if window
        else ""
    )
    value = _rounded(metric, _aggregate(metric, f"base.{VALUE}"))
    return (
        f"with base as ({base_sql(metric)}), periods as (select distinct {time} from base) "  # noqa: S608
        f"select periods.{time} as {time}, {value} as {name} "
        f"from periods join base on base.{time} <= periods.{time}{bound} "
        f"group by periods.{time}"
    )


def _parts(metric: ResolvedMetric) -> tuple[str, list[str]]:
    """The CTEs of the parts and of their periods, and the part names."""
    time = metric.time_dimension
    names = list(metric.parts)
    for part in metric.parts.values():
        if part.time_dimension != time or part.metric.grain != metric.metric.grain:
            raise ConfigError(
                f"{metric.path}: part `{part.metric.id}` has time dimension "
                f"`{part.time_dimension}` at grain `{part.metric.grain}`, but `{metric.metric.id}`"
                f" has `{time}` at grain `{metric.metric.grain}`."
            )
    ctes = [f"{name} as ({metric_sql(metric.parts[name])})" for name in names]
    union = " union ".join(f"select {time} from {name}" for name in names)  # noqa: S608
    ctes.append(f"periods as ({union})")
    return "with " + ", ".join(ctes), names


def _joined(metric: ResolvedMetric, names: list[str]) -> str:
    time = metric.time_dimension
    return "from periods " + " ".join(
        f"left join {name} on {name}.{time} = periods.{time}" for name in names
    )


def _ratio(metric: ResolvedMetric) -> str:
    """numerator / denominator per period; null when the denominator is 0 or missing."""
    head, names = _parts(metric)
    time, name = metric.time_dimension, metric.metric.id
    numerator, denominator = str(metric.metric.numerator), str(metric.metric.denominator)
    value = _rounded(metric, f"safe_divide({numerator}.{numerator}, {denominator}.{denominator})")
    return f"{head} select periods.{time} as {time}, {value} as {name} {_joined(metric, names)}"


def _derived(metric: ResolvedMetric) -> str:
    """The expression over the parts, per period; a part without a row for it is null."""
    head, names = _parts(metric)
    time, name = metric.time_dimension, metric.metric.id
    value = _rounded(metric, f"({metric.metric.expression})")
    return f"{head} select periods.{time} as {time}, {value} as {name} {_joined(metric, names)}"
