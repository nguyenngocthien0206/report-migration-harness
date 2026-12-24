"""Pipelines (SPEC 5.7), reconciliation (25), control figures and monitors (28.2)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import (
    AfterNode,
    BindingHints,
    ContractId,
    Cron,
    DateTime,
    Identifier,
    Level,
    Model,
    MonitorId,
    Number,
    PipelineId,
    PortRef,
    Reader,
    ReconId,
    Schedule,
    ScheduleOrAfter,
    Slug,
    Text,
    TimeZone,
    Tolerance,
)


class NodeSchedule(Model):
    """A schedule of one node. Without a time zone it uses the one of the pipeline."""

    cron: Cron
    timezone: TimeZone | None = None


class Node(Model):
    """One step of a pipeline."""

    id: Identifier
    type: Literal["ingestion", "transform", "recon", "monitor", "report", "delivery"]
    ref: Text
    schedule: NodeSchedule | None = None
    binding: Identifier | None = None


class Retries(Model):
    """What happens after a failed run."""

    count: Annotated[int, Field(ge=0)]
    backoff_seconds: Annotated[int, Field(ge=0)] = 0


class Timeouts(Model):
    """Longest allowed run times."""

    node_seconds: Annotated[int, Field(gt=0)] | None = None
    pipeline_seconds: Annotated[int, Field(gt=0)] | None = None


class PipelineSla(Model):
    """When the pipeline must be done."""

    complete_by: Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class OnFailure(Model):
    """Who hears about a failure."""

    notify: Annotated[list[Reader], Field(min_length=1)]


class PipelineSpec(Model):
    """`pipelines/<name>.pipeline.yaml`."""

    id: PipelineId
    description: Text
    nodes: Annotated[list[Node], Field(min_length=1)]
    edges: list[Annotated[list[Identifier], Field(min_length=2, max_length=2)]] = []
    schedule: Schedule
    retries: Retries | None = None
    timeouts: Timeouts | None = None
    sla: PipelineSla | None = None
    on_failure: OnFailure
    owner: Text
    binding_hints: BindingHints = {}


class ReconSide(Model):
    """One side of a reconciliation: a contract, an ingestion spec or a control figure file."""

    ref: Text
    filter: Text | None = None


class ReconMeasure(Model):
    """One total that must tie out."""

    name: Identifier
    left_expr: Text
    right_expr: Text
    agg: Literal["sum", "count", "min", "max", "avg"] | None = None
    abs_tolerance: Tolerance = 0
    rel_tolerance: Tolerance = 0
    reason: Text | None = None


class Checksums(Model):
    """Column checksums."""

    columns: Annotated[list[Identifier], Field(min_length=1)]
    method: Literal["row_hash"] = "row_hash"


class BridgeItem(Model):
    """A known reason why both sides differ."""

    name: Identifier
    description: Text
    predicate: Text
    expected: Literal["reduces", "increases"]


class ReconSpec(Model):
    """`reconciliations/<scope>/<name>.recon.yaml`."""

    id: ReconId
    level: Literal["L0", "L1", "L2", "L3", "L4"]
    description: Text
    owner: Text
    severity: Level
    left: ReconSide
    right: ReconSide
    grain: list[Identifier] = []
    left_grain_expr: dict[Identifier, Text] = {}
    right_grain_expr: dict[Identifier, Text] = {}
    counts: bool
    measures: list[ReconMeasure] = []
    checksums: Checksums | None = None
    bridge: list[BridgeItem] = []
    schedule: AfterNode | None = None
    binding_hints: BindingHints = {}

    @model_validator(mode="after")
    def _level_is_in_the_id(self) -> Self:
        if self.id.split(".")[1] != self.level.lower():
            raise ValueError(f"level is `{self.level}`, but the id is `{self.id}`")
        return self

    @model_validator(mode="after")
    def _something_is_compared(self) -> Self:
        if not (self.measures or self.counts or self.checksums):
            raise ValueError("nothing is compared: name `measures`, `checksums` or `counts: true`")
        return self


class Figure(Model):
    """One number provided by the business."""

    grain: Annotated[dict[Identifier, JsonValue], Field(min_length=1)]
    measure: Identifier
    value: Number
    unit: Text


class ControlFigures(Model):
    """`reconciliations/control_figures/<source>/<period>.yaml`. An oracle."""

    source: Identifier
    period: Text
    provided_by: Text
    provided_at: DateTime
    figures: Annotated[list[Figure], Field(min_length=1)]
    sign_off: Text


class Routing(Model):
    """Where alerts of one monitor go."""

    channels: list[Identifier] = []
    to: list[Reader] = []


class MonitorSpec(Model):
    """`monitors/<name>.monitor.yaml`."""

    id: MonitorId
    description: Text | None = None
    target: ContractId | PortRef
    type: Literal[
        "freshness",
        "volume",
        "schema_drift",
        "quality",
        "reconciliation",
        "shadow_parity",
        "kpi_drift",
        "pipeline_health",
        "cost_performance",
    ]
    params: dict[Slug, JsonValue] = {}
    schedule: ScheduleOrAfter
    severity: Level
    routing: Routing | None = None
    owner: Text
