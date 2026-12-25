"""The canonical SQL of a metric, generated from its definition (SPEC 15.2, D-004).

The SQL is built from a checked pack definition and then checked against the canonical catalog
(NEU-002), so the f-strings below build no query from user input.

Every metric query returns two columns: the period start of its time dimension, named after the
time dimension, and the value, named after the metric. A period without qualifying rows gives no
row. The `sql_views` binding renders this SQL; other bindings read the same definition.

A metric with `currency.convert` joins each row to its exchange rate (Q-121). An amount that is in
the target currency keeps its value. A period with an amount that has no rate gives null, never
the sum of the others.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harness.core.artifacts.knowledge import CurrencyConversion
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
UNCONVERTED = "unconverted"  # 1 for an amount without a rate, else 0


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
    columns, joined = f"{measure.expr} as {VALUE}", ""
    if metric.conversion:
        columns = f"{value_expr(metric)} as {VALUE}, {unconverted_expr(metric)} as {UNCONVERTED}"
        joined = f" left join ({rates_sql(metric)}) as harness_rates on {rate_match(metric)}"
    return (
        f"select {period_of(metric)} as {time}, {columns} "  # noqa: S608
        f"from {entity.name}{joined}{_where(metric)}"
    )


def rate_column(metric: ResolvedMetric) -> str:
    """The column of `rates_sql` with the rate. It names the metric, so two joins never clash."""
    return f"harness_rate_{metric.metric.id}"


def rates_sql(metric: ResolvedMetric) -> str:
    """The rates that the metric may use: the date, the currency and the rate.

    The columns get names of their own, because the entity may have a column `rate` too.
    """
    convert, name = _conversion(metric), metric.metric.id
    return (
        f"select rate_date as harness_rate_date_{name}, "  # noqa: S608
        f"from_currency as harness_rate_from_{name}, rate as {rate_column(metric)} "
        f"from {convert.entity} where to_currency = '{convert.to}' "
        f"and rate_type = {_quoted(convert.rate_type)}"
    )


def rate_match(metric: ResolvedMetric) -> str:
    """Which row of `rates_sql` belongs to a row of the entity."""
    unit = {"day": "day", "month_start": "month"}[_conversion(metric).rate_date]
    name = metric.metric.id
    return (
        f"harness_rate_date_{name} = date_trunc('{unit}', {metric.time_dimension}) "
        f"and harness_rate_from_{name} = {_currency(metric)}"
    )


def value_expr(metric: ResolvedMetric) -> str:
    """The measure of one row, in the target currency when the metric converts."""
    measure = metric.metric.measure
    expr = measure.expr if measure else ""
    if not metric.conversion:
        return expr
    return (
        f"case when {_currency(metric)} = '{metric.conversion.to}' then ({expr}) "
        f"else ({expr}) * {rate_column(metric)} end"
    )


def unconverted_expr(metric: ResolvedMetric) -> str:
    """1 for a row with an amount that has no rate, or no currency; else 0."""
    measure = metric.metric.measure
    expr = measure.expr if measure else ""
    return f"case when ({expr}) is not null and ({value_expr(metric)}) is null then 1 else 0 end"


def _conversion(metric: ResolvedMetric) -> CurrencyConversion:
    if metric.conversion is None:
        raise ConfigError(f"{metric.path}: the metric converts no currency.")
    return metric.conversion


def _currency(metric: ResolvedMetric) -> str:
    """The currency of a row: its column, or the fixed code."""
    currency = metric.metric.currency
    if currency is None:  # pragma: no cover - only a metric that converts comes here
        raise ConfigError(f"{metric.path}: no currency.")
    return currency.column or _quoted(str(currency.const))


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _aggregate(metric: ResolvedMetric, table: str = "") -> str:
    """The aggregate of the base rows; null when one of them could not be converted."""
    measure = metric.metric.measure
    if measure is None:  # pragma: no cover - the model refuses it
        raise ConfigError(f"{metric.path}: no measure.")
    total = AGGREGATES[measure.agg].format(f"{table}{VALUE}")
    if not metric.conversion:
        return total
    return f"case when max({table}{UNCONVERTED}) = 0 then {total} end"


def _simple(metric: ResolvedMetric) -> str:
    time, name = metric.time_dimension, metric.metric.id
    value = _rounded(metric, _aggregate(metric))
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
    value = _rounded(metric, _aggregate(metric, "base."))
    return (
        f"with base as ({base_sql(metric)}), periods as (select distinct {time} from base) "  # noqa: S608
        f"select periods.{time} as {time}, {value} as {name} "
        f"from periods join base on base.{time} <= periods.{time}{bound} "
        f"group by periods.{time}"
    )


def _parts(metric: ResolvedMetric) -> tuple[str, list[str]]:
    """The CTEs of the parts and of their periods, and the part names.

    The parts have the grain of the metric (`metrics.resolve`), but maybe another time column.
    """
    names = list(metric.parts)
    ctes = [f"{_cte(metric, name)} as ({metric_sql(metric.parts[name])})" for name in names]
    union = " union ".join(
        f"select {_time_of(metric, name)} from {_cte(metric, name)}"  # noqa: S608
        for name in names
    )
    ctes.append(f"periods as ({union})")
    return "with " + ", ".join(ctes), names


def _cte(metric: ResolvedMetric, name: str) -> str:
    """The CTE of a part. One with the name of an entity would hide the entity from the parts."""
    return f"harness_part_{name}" if name in metric.entities() else name


def _time_of(metric: ResolvedMetric, name: str) -> str:
    """The time column of a part, under the name of the metric's own."""
    own, time = metric.parts[name].time_dimension, metric.time_dimension
    return time if own == time else f"{own} as {time}"


def _joined(metric: ResolvedMetric, names: list[str]) -> str:
    time = metric.time_dimension
    return "from periods " + " ".join(
        f"left join {cte} on {cte}.{metric.parts[name].time_dimension} = periods.{time}"
        for name, cte in ((name, _cte(metric, name)) for name in names)
    )


def _ratio(metric: ResolvedMetric) -> str:
    """numerator / denominator per period; null when the denominator is 0 or missing."""
    head, names = _parts(metric)
    time, name = metric.time_dimension, metric.metric.id
    numerator, denominator = str(metric.metric.numerator), str(metric.metric.denominator)
    top, bottom = _cte(metric, numerator), _cte(metric, denominator)
    value = _rounded(metric, f"safe_divide({top}.{numerator}, {bottom}.{denominator})")
    return f"{head} select periods.{time} as {time}, {value} as {name} {_joined(metric, names)}"


def _derived(metric: ResolvedMetric) -> str:
    """The expression over the parts, per period; a part without a row for it is null."""
    head, names = _parts(metric)
    time, name = metric.time_dimension, metric.metric.id
    value = _rounded(metric, f"({metric.metric.expression})")
    return f"{head} select periods.{time} as {time}, {value} as {name} {_joined(metric, names)}"
