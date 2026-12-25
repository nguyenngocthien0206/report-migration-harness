"""The semantic models, metrics and time spine of a MetricFlow project (see `binding`)."""

from __future__ import annotations

from typing import Any

from harness.core.semantic.models import SemanticEntity, SemanticJob, SemanticMetric
from harness.core.sql.expressions import column_names, template_columns
from harness.errors import ConfigError

SPINE = "metricflow_time_spine"
TIME_TYPES = ("date", "timestamp")
AGGREGATIONS = {
    "sum": "sum",
    "count": "count",
    "count_distinct": "count_distinct",
    "avg": "average",
    "min": "min",
    "max": "max",
}


def entity_sql(entity: SemanticEntity, job: SemanticJob) -> str:
    """The entity as it is, with the exchange rate of each row for every metric that converts."""
    converting = [m for m in job.metrics if m.entity == entity.name and m.conversion]
    if not converting:
        return f"select * from {entity.relation}"  # noqa: S608
    columns, joins = ["hsm_rows.*"], []
    for number, item in enumerate(converting, 1):
        convert = item.conversion
        if convert is None:  # pragma: no cover - filtered above
            continue
        columns.append(convert.rate_column)
        joins.append(
            f"left join ({convert.rates_sql}) as hsm_rates_{number} on {convert.match_sql}"
        )
    head = f"select {', '.join(columns)}\nfrom {entity.relation} as hsm_rows"
    return "\n".join([head, *joins])


def spine(bases: list[SemanticMetric]) -> str:
    """The periods that have qualifying rows, at day granularity for MetricFlow."""
    if not bases:
        raise ConfigError("A metric without a simple or cumulative part has no periods.")
    return "\nunion\n".join(
        f"-- periods of {item.ref}\n"
        f"select distinct cast({item.time_dimension} as date) as date_day "
        f"from ({item.base_sql}) as hsm_periods"
        for item in bases
    )


def semantic(job: SemanticJob) -> dict[str, Any]:
    """The content of `semantic.yml`: the time spine, a semantic model per entity, the metrics."""
    models = [
        {
            "name": SPINE,
            "time_spine": {"standard_granularity_column": "date_day"},
            "columns": [{"name": "date_day", "granularity": "day"}],
        }
    ]
    metrics: list[dict[str, Any]] = []
    for item in job.metrics:
        metrics.extend(_metrics(item, job))
    return {
        "version": 2,
        "models": models,
        "semantic_models": [_semantic_model(entity, job) for entity in job.entities],
        "metrics": metrics,
    }


def _semantic_model(entity: SemanticEntity, job: SemanticJob) -> dict[str, Any]:
    """The entity with a dimension per column and a measure per metric that reads it."""
    dimensions: list[dict[str, Any]] = []
    for column in entity.columns:
        if column.logical_type in TIME_TYPES:
            dimensions.append(
                {"name": column.name, "type": "time", "type_params": {"time_granularity": "day"}}
            )
        else:
            dimensions.append({"name": column.name, "type": "categorical"})
    for name in sorted(_exact(entity, job)):
        dimensions.append({"name": f"{name}_exact", "type": "categorical", "expr": name})
    names = {column.name for column in entity.columns}
    measures = []
    for item in job.metrics:
        if item.entity != entity.name or item.measure_sql is None:
            continue
        period = _period_name(item)
        if period not in names:
            names.add(period)
            dimensions.append(
                {
                    "name": period,
                    "type": "time",
                    "expr": item.period_sql,
                    "type_params": {"time_granularity": "day"},
                }
            )
        measures.append(
            {
                "name": f"hsm_value_{item.id}",
                "agg": AGGREGATIONS[str(item.agg)],
                "expr": item.measure_sql,
                "agg_time_dimension": period,
            }
        )
        if item.conversion:
            measures.append(
                {
                    "name": f"hsm_unconverted_{item.id}",
                    "agg": "max",
                    "expr": item.conversion.unconverted_sql,
                    "agg_time_dimension": period,
                }
            )
    return {
        "name": entity.name,
        "description": f"The reference entity `{entity.name}`.",
        "model": f"ref('hsm_entity_{entity.name}')",
        "defaults": {"agg_time_dimension": measures[0]["agg_time_dimension"]} if measures else {},
        "primary_entity": entity.name,
        "dimensions": dimensions,
        "measures": measures,
    }


def _period_name(item: SemanticMetric) -> str:
    """The time dimension a measure is aggregated by: the column, or its period start."""
    if item.period_sql == item.time_dimension:
        return item.time_dimension
    return f"{item.time_dimension}_{item.grain}_start"


def _exact(entity: SemanticEntity, job: SemanticJob) -> set[str]:
    """The timestamp columns of the entity that a filter reads."""
    read = {
        name
        for item in job.metrics
        if item.entity == entity.name
        for text in item.filters
        for name in column_names(text)
    }
    return {c.name for c in entity.columns if c.logical_type == "timestamp" and c.name in read}


def _filters(item: SemanticMetric, job: SemanticJob) -> list[str]:
    """The metric's filters as MetricFlow filters on the dimensions of its entity."""
    exact = {name for e in job.entities if e.name == item.entity for name in _exact(e, job)}

    def dimension(column: str) -> str:
        name = f"{column}_exact" if column in exact else column
        return f"{{{{ Dimension('{item.entity}__{name}') }}}}"

    return [template_columns(text, job.dialect, dimension) for text in item.filters_sql]


def _metrics(item: SemanticMetric, job: SemanticJob) -> list[dict[str, Any]]:
    """The MetricFlow metrics of one canonical metric, `<id>` last.

    A metric that is rounded or converted is a derived metric over `hsm_raw_<id>`.
    """
    plain = item.rounding is None and item.conversion is None
    name = item.id if plain else f"hsm_raw_{item.id}"
    label = item.label if plain else f"{item.label} (before rounding)"
    base: dict[str, Any] = {"name": name, "label": label, "description": item.description}
    if item.filters_sql:
        base["filter"] = _filters(item, job)
    if item.type == "simple":
        base |= {"type": "simple", "type_params": {"measure": f"hsm_value_{item.id}"}}
    elif item.type == "cumulative":
        params: dict[str, Any] = {"measure": f"hsm_value_{item.id}"}
        if item.window is not None:
            unit = item.window.unit if item.window.value == 1 else f"{item.window.unit}s"
            params["cumulative_type_params"] = {"window": f"{item.window.value} {unit}"}
        base |= {"type": "cumulative", "type_params": params}
    elif item.type == "ratio":
        base |= {
            "type": "ratio",
            "type_params": {"numerator": item.numerator, "denominator": item.denominator},
        }
    else:
        base |= {
            "type": "derived",
            "type_params": {
                "expr": item.expression_sql,
                "metrics": [{"name": part} for part in item.parts],
            },
        }
    if plain:
        return [base]
    found, value = [base], name
    if item.conversion:
        guard = f"hsm_unconverted_{item.id}"
        params = base["type_params"] | {"measure": guard}
        label = f"{item.label} (1 when an amount has no rate)"
        found.append(base | {"name": guard, "label": label, "type_params": params})
        value = f"case when {guard} = 0 then {name} end"
    final = {
        "name": item.id,
        "label": item.label,
        "description": item.description,
        "type": "derived",
        "type_params": {
            "expr": value if item.rounding is None else f"round({value}, {item.rounding})",
            "metrics": [{"name": entry["name"]} for entry in found],
        },
    }
    return [*found, final]
