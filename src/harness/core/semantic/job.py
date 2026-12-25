"""Build the job of a semantic binding from a resolved metric (see `models.SemanticJob`)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harness.core.ingestion.job import read_typemap
from harness.core.ingestion.types import ColumnKind, physical_type
from harness.core.planner import read_profile
from harness.core.project import Project
from harness.core.semantic.compile import (
    base_sql,
    metric_sql,
    parameters,
    period_of,
    rate_column,
    rate_match,
    rates_sql,
    rendered,
    unconverted_expr,
    value_expr,
)
from harness.core.semantic.metrics import ResolvedMetric
from harness.core.semantic.models import (
    Conversion,
    EntityColumn,
    SemanticEntity,
    SemanticJob,
    SemanticMetric,
    Window,
)
from harness.core.sql.expressions import first_expression
from harness.core.sql.files import render_text
from harness.errors import ConfigError

KINDS: dict[str, ColumnKind] = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "date": "date",
    "timestamp": "timestamp",
    "time": "time",
}


def semantic_job(
    project: Project,
    metric: ResolvedMetric,
    platform: str,
    relations: Mapping[str, str] | None = None,
) -> SemanticJob:
    """The job of one metric on one platform; an entity is read from `relations`, else its name."""
    where = {name: (relations or {}).get(name, name) for name in metric.entities()}
    return SemanticJob(
        platform=platform,
        dialect=read_profile(project, platform).sql_dialect,
        metric=metric.metric.id,
        metrics=tuple(_compiled(project, item, platform, where) for item in ordered(metric)),
        entities=tuple(
            _entity(project, platform, metric, name, where[name])
            for name in sorted(metric.entities())
        ),
    )


def ordered(metric: ResolvedMetric) -> list[ResolvedMetric]:
    """The metric and every part below it, each part before the metrics built on it, once."""
    found: dict[str, ResolvedMetric] = {}

    def visit(item: ResolvedMetric) -> None:
        for part in item.parts.values():
            visit(part)
        found.setdefault(item.metric.id, item)

    visit(metric)
    return list(found.values())


def _compiled(
    project: Project, item: ResolvedMetric, platform: str, relations: Mapping[str, str]
) -> SemanticMetric:
    definition = item.metric
    measure = definition.measure
    base = None
    native: dict[str, Any] = {}
    if definition.type in ("simple", "cumulative") and measure is not None:
        base = rendered(project, item, base_sql(item), platform, relations)

        def expr(text: str) -> str:
            return _expression(project, item, platform, text, relations)

        native = {
            "measure_sql": expr(value_expr(item)),
            "filters_sql": tuple(expr(text) for text in definition.filters),
            "period_sql": expr(period_of(item)),
        }
        if convert := item.conversion:
            native["conversion"] = Conversion(
                **convert.model_dump(),
                rate_column=rate_column(item),
                rates_sql=rendered(project, item, rates_sql(item), platform, relations),
                match_sql=expr(rate_match(item)),
                unconverted_sql=expr(unconverted_expr(item)),
            )
    window = definition.window
    return SemanticMetric(
        ref=item.ref,
        pack=item.pack,
        id=definition.id,
        version=definition.version,
        type=definition.type,
        label=definition.name_en,
        description=definition.description_en,
        time_dimension=item.time_dimension,
        grain=definition.grain,
        sql=rendered(project, item, metric_sql(item), platform, relations),
        base_sql=base,
        entity=definition.entity,
        agg=measure.agg if measure else None,
        measure_expr=measure.expr if measure else None,
        filters=tuple(definition.filters),
        numerator=definition.numerator,
        denominator=definition.denominator,
        expression=definition.expression,
        expression_sql=(
            _expression(project, item, platform, definition.expression, {})
            if definition.expression
            else None
        ),
        window=Window(value=window.value, unit=window.unit) if window else None,
        rounding=definition.rounding.decimals if definition.rounding else None,
        unit=definition.unit,
        parameters={name: value for name, (_, value) in sorted(parameters(item).items())},
        parts=tuple(item.parts),
        **native,
    )


def _expression(
    project: Project,
    item: ResolvedMetric,
    platform: str,
    text: str,
    relations: Mapping[str, str],
) -> str:
    """One canonical expression in the platform's SQL, parameters bound to their defaults.

    It reads the metric's entity, or the parts' ids of a derived metric.
    """
    source = f" from {item.entity.name}" if item.entity else ""
    sql = render_text(
        project,
        f"select {text} as harness_value{source}",
        platform,
        relations,
        None,
        parameters(item),
    )
    return first_expression(sql, read_profile(project, platform).sql_dialect)


def _entity(
    project: Project, platform: str, metric: ResolvedMetric, name: str, relation: str
) -> SemanticEntity:
    typemap = read_typemap(project, platform)
    entity = metric.entities()[name]
    columns = []
    for column, logical in entity.columns.items():
        if logical not in KINDS:
            raise ConfigError(
                f"`{name}.{column}` has logical type `{logical}`, unknown to {platform}."
            )
        kind, _, _ = physical_type(typemap, KINDS[logical], None, None)
        columns.append(EntityColumn(name=column, logical_type=logical, physical_type=kind))
    return SemanticEntity(name=name, relation=relation, columns=tuple(columns))
