"""The job of a semantic binding: one metric with its parts and entities, ready for any binding.

Every binding gets the same job and decides nothing on its own: the SQL is generated from the
canonical definition and rendered for the platform here, so two bindings stay comparable. A
binding that speaks its own language (MetricFlow, Ossie) reads the definition fields; one that
runs SQL (`sql_views`) reads `sql`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from harness.core.artifacts.base import Model


class EntityColumn(Model):
    """A column of a reference entity: its logical type and its type on the platform."""

    name: str
    logical_type: str
    physical_type: str


class SemanticEntity(Model):
    """A reference entity of a pack, read from `relation` (a fixture table when testing)."""

    name: str
    relation: str
    columns: tuple[EntityColumn, ...]


class Window(Model):
    """The trailing window of a cumulative metric."""

    value: int
    unit: Literal["minute", "hour", "day", "week", "month"]


class Conversion(Model):
    """How a metric brings its amounts into one currency, rendered for the platform (Q-121).

    `rates_sql` selects the rates, `match_sql` joins one of them to a row of the entity, and
    `unconverted_sql` is 1 for a row whose amount has no rate. All their names are of this metric
    only. `measure_sql` of the metric reads `rate_column`.
    """

    to: str
    entity: str
    rate_type: str
    rate_date: Literal["month_start", "day"]
    rate_column: str
    rates_sql: str
    match_sql: str
    unconverted_sql: str


class SemanticMetric(Model):
    """One metric, compiled for one platform.

    `sql` is the whole metric query: one row per period with qualifying rows, two columns,
    `time_dimension` and `id`. `base_sql` (simple and cumulative metrics) gives one row per
    qualifying entity row: the period start, named after `time_dimension`, and `value`. Both are
    canonical SQL rendered for the platform, and so are `expression_sql`, the expression of a
    derived metric over its parts' ids, and, for simple and cumulative metrics, `measure_sql`,
    `filters_sql` and `period_sql` (the period start of a row), over the entity's columns, with
    parameters bound to their defaults. `filters` and `expression` stay canonical, for the bindings
    that translate the definition themselves.
    """

    ref: str
    pack: str
    id: str
    version: str
    type: Literal["simple", "ratio", "derived", "cumulative"]
    label: str
    description: str
    time_dimension: str
    grain: Literal["day", "week", "month", "quarter", "year"]
    sql: str
    base_sql: str | None = None
    entity: str | None = None
    agg: str | None = None
    measure_expr: str | None = None
    filters: tuple[str, ...] = ()
    numerator: str | None = None
    denominator: str | None = None
    expression: str | None = None
    expression_sql: str | None = None
    measure_sql: str | None = None
    filters_sql: tuple[str, ...] = ()
    period_sql: str | None = None
    window: Window | None = None
    rounding: int | None = None
    unit: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    parts: tuple[str, ...] = ()
    conversion: Conversion | None = None


class SemanticJob(Model):
    """A metric and every metric it is built from, parts first, with the entities they read."""

    platform: str
    dialect: str
    metric: str
    metrics: tuple[SemanticMetric, ...]
    entities: tuple[SemanticEntity, ...]

    def get(self, metric_id: str) -> SemanticMetric:
        """The metric of the job with this id."""
        for item in self.metrics:
            if item.id == metric_id:
                return item
        raise KeyError(metric_id)
