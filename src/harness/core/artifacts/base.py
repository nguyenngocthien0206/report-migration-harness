"""Base model and value types shared by all harness artifacts."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    JsonValue,
    StringConstraints,
    Tag,
)

type Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
type Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
type Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_.-]*$")]
type Version = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$")]
type Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
type PrefixedSha256 = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
type Date = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
type DateTime = Annotated[
    str,
    StringConstraints(
        pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$",
    ),
]
type Month = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
type Cron = Annotated[str, StringConstraints(pattern=r"^\S+( \S+){4}$")]
type Number = int | float
type Tolerance = Annotated[int | float, Field(ge=0)]

type QuestionId = Annotated[str, StringConstraints(pattern=r"^Q-\d{3}$")]
type SecretName = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*$")]
type MigrationId = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,5}-\d{3,}$")]
type ContractId = Annotated[
    str,
    StringConstraints(pattern=r"^(sys|land|in|legacy|mart|ref)\.[a-z0-9_-]+\.[a-z0-9_-]+$"),
]
type ProductId = Annotated[str, StringConstraints(pattern=r"^(legacy|target)(\.[a-z0-9_-]+)+$")]
type PortRef = Annotated[
    str, StringConstraints(pattern=r"^(legacy|target)(\.[a-z0-9_-]+)+/[a-z0-9_-]+$")
]
type IngestId = Annotated[str, StringConstraints(pattern=r"^ing\.[a-z0-9_-]+\.[a-z0-9_-]+$")]
type TransformId = Annotated[
    str,
    StringConstraints(
        pattern=r"^tr\.(staging|intermediate|mart)\.[a-z0-9_-]+\.[a-z0-9_-]+$",
    ),
]
type PipelineId = Annotated[str, StringConstraints(pattern=r"^pl(\.[a-z0-9_-]+)+$")]
type ReconId = Annotated[str, StringConstraints(pattern=r"^rec\.l[0-4](\.[a-z0-9_-]+)+$")]
type MonitorId = Annotated[str, StringConstraints(pattern=r"^mon(\.[a-z0-9_-]+)+$")]
type DeliveryId = Annotated[str, StringConstraints(pattern=r"^dlv(\.[a-z0-9_-]+)+$")]
type ReportId = Annotated[str, StringConstraints(pattern=r"^rpt(\.[a-z0-9_-]+)+$")]
type AccessPolicyId = Annotated[str, StringConstraints(pattern=r"^acc(\.[a-z0-9_-]+)+$")]
type MetricRef = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+/[a-z0-9_]+@\d+$")]

type Group = Annotated[str, StringConstraints(pattern=r"^group:[a-z0-9_-]+$")]
type Reader = Annotated[str, StringConstraints(pattern=r"^(group|role):[a-z0-9_-]+$")]
type Role = Literal[
    "data_owner",
    "data_steward",
    "sme",
    "platform_owner",
    "compliance",
    "security",
    "migration_lead",
    "uat_tester",
    "ops_oncall",
    "governance_board",
    "harness_maintainer",
]
type Gate = Literal["G1", "G2", "G3", "G4", "G5", "G6"]
type Level = Literal["critical", "high", "medium", "low"]
type FindingSeverity = Literal["error", "warning", "info"]
type LogicalType = Literal[
    "string",
    "integer",
    "number",
    "boolean",
    "date",
    "timestamp",
    "time",
    "array",
    "object",
]
type BindingHints = dict[str, dict[str, JsonValue]]


class Model(BaseModel):
    """Base of every artifact. An unknown key is an error (D-044)."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Schedule(Model):
    """When something runs, in a named time zone."""

    cron: Cron
    timezone: Text


class AfterNode(Model):
    """Runs inside a pipeline, after one of its nodes."""

    pipeline: PipelineId
    after: Identifier


def _schedule_type(value: Any) -> str:
    """Tell a clock schedule from a pipeline one, so that errors name the right fields."""
    after = isinstance(value, AfterNode) or (isinstance(value, dict) and "pipeline" in value)
    return "in a pipeline" if after else "by clock"


type ScheduleOrAfter = Annotated[
    Annotated[Schedule, Tag("by clock")] | Annotated[AfterNode, Tag("in a pipeline")],
    Discriminator(_schedule_type),
]


class Duration(Model):
    """A length of time."""

    value: Annotated[int, Field(gt=0)]
    unit: Literal["minute", "hour", "day", "week", "month"]


class Latency(Model):
    """How old data may be. Units as in ODCS `slaProperties`."""

    value: Annotated[int | float, Field(gt=0)]
    unit: Literal["m", "h", "d"]


class Parameter(Model):
    """A named, typed parameter, used as `:name` in canonical SQL."""

    type: LogicalType
    default: JsonValue = None
    description: Text | None = None


class ApprovalRule(Model):
    """Who must approve."""

    all_of: list[Role] = []
    any_of: list[Role] = []
    add_if_regulatory: list[Role] = []
    add_if_control_figure_impact: list[Role] = []
