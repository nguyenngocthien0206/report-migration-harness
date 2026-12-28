"""Report specs (SPEC 40), deliveries (34.2) and reference data (33)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import (
    ApprovalRule,
    BindingHints,
    ContractId,
    DeliveryId,
    Group,
    Identifier,
    MetricRef,
    Model,
    Parameter,
    PortRef,
    ReportId,
    Schedule,
    Slug,
    Text,
)

type Aggregation = Literal["sum", "avg", "min", "max", "count", "none", "ratio"]


class Aggregated(Model):
    """How a shown number is made from the rows of its cell (Q-127).

    `none` shows the value of the only row, and more than one row is an error. `count` counts the
    values that are not null. `ratio` divides the sum of `numerator` by the sum of `denominator`, so
    that a total is the ratio of the totals; the number then has a new name, not that of a column.
    """

    aggregation: Aggregation
    numerator: Identifier | None = None
    denominator: Identifier | None = None

    @model_validator(mode="after")
    def _ratio_has_its_parts(self) -> Self:
        parts = [part for part in (self.numerator, self.denominator) if part is not None]
        if len(parts) != (2 if self.aggregation == "ratio" else 0):
            raise ValueError("`numerator` and `denominator` go with `aggregation: ratio`")
        return self


class ReportParameter(Parameter):
    """A value the reader can choose."""

    name: Identifier
    allowed_values_from: Text | None = None


class MetricRequest(Model):
    """Metrics asked from the semantic layer."""

    metrics: Annotated[list[MetricRef], Field(min_length=1)]
    dimensions: list[Identifier] = []
    filters: list[Text] = []
    grain: Identifier | None = None


class Dataset(Model):
    """Data of a report: canonical SQL over an output port, or a metric request."""

    name: Identifier
    from_: PortRef | Literal["metric"] = Field(alias="from")
    select: Text | None = None
    request: MetricRequest | None = None

    @model_validator(mode="after")
    def _one_way_to_read(self) -> Self:
        if self.from_ == "metric" and (self.request is None or self.select is not None):
            raise ValueError("a dataset `from: metric` needs `request` and no `select`")
        if self.from_ != "metric" and (self.select is None or self.request is not None):
            raise ValueError("a dataset from an output port needs `select` and no `request`")
        return self


class Value(Aggregated):
    """A value field of a pivot."""

    field: Identifier


class NamedBlock(Model):
    """A block. Its name lets `report_parity` point at it as `<page>/<name>` (Q-129)."""

    name: Identifier | None = None


class TextBlock(NamedBlock):
    """Markdown text."""

    type: Literal["text"]
    text_en: Text
    text_vi: Text


class KpiBlock(NamedBlock, Aggregated):
    """One number."""

    type: Literal["kpi"]
    dataset: Identifier
    value: Identifier
    label_en: Text
    label_vi: Text


class TableBlock(NamedBlock):
    """A plain table."""

    type: Literal["table"]
    dataset: Identifier
    columns: list[Identifier] = []


class Totals(Model):
    """Which totals are shown: `rows` adds one per row (at the right), `columns` one per column."""

    rows: bool = False
    columns: bool = False


class PivotBlock(NamedBlock):
    """A cross table."""

    type: Literal["pivot"]
    dataset: Identifier
    rows: list[Identifier]
    columns: list[Identifier]
    values: Annotated[list[Value], Field(min_length=1)]
    filters: list[Text] = []
    totals: Totals = Totals()


class ChartBlock(NamedBlock, Aggregated):
    """A chart of one number `y` by `x`, and by `series` when it is given."""

    type: Literal["chart"]
    aggregation: Aggregation = "none"
    chart: Literal["bar", "line", "area", "column", "pie", "scatter"]
    dataset: Identifier
    x: Identifier
    y: Identifier
    series: Identifier | None = None


type Block = Annotated[
    TextBlock | KpiBlock | TableBlock | PivotBlock | ChartBlock, Field(discriminator="type")
]


class Page(Model):
    """One page."""

    name: Identifier
    title_en: Text
    title_vi: Text
    blocks: Annotated[list[Block], Field(min_length=1)]


class ConditionalFormat(Model):
    """Formatting that depends on the value: a comparison with a number, and a meaning (Q-128)."""

    column: Identifier
    when: Annotated[str, Field(pattern=r"^(<|<=|>|>=|=|<>) ?-?[0-9]+(\.[0-9]+)?$")]
    style: Literal["good", "warning", "bad"]


class Label(Model):
    """What the reader sees instead of a column name."""

    en: Text
    vi: Text


class Formatting(Model):
    """How numbers and names are shown. A column without a label shows its name (Q-128)."""

    labels: dict[Identifier, Label] = {}
    numbers: dict[Identifier, Text] = {}
    units: dict[Identifier, Text] = {}
    conditional: list[ConditionalFormat] = []


class Refresh(Model):
    """When the report is built. Without a schedule it is on demand."""

    schedule: Schedule | None = None
    deliveries: list[DeliveryId] = []


class ReportSpec(Model):
    """`reports/<domain>/<name>.report.yaml`."""

    id: ReportId
    title_en: Text
    title_vi: Text
    owner: Text
    audience: Annotated[list[Group], Field(min_length=1)]
    replaces: list[Text] = []
    parameters: list[ReportParameter] = []
    datasets: Annotated[list[Dataset], Field(min_length=1)]
    pages: Annotated[list[Page], Field(min_length=1)]
    formatting: Formatting = Formatting()
    refresh: Refresh
    binding_hints: BindingHints = {}


class RunValue(Model):
    """A parameter value worked out when the delivery runs."""

    source: Literal["run_context"]
    rule: Text


class DeliverySource(Model):
    """What is delivered: a report, or rows of an output port."""

    report: ReportId | None = None
    port: PortRef | None = None
    filter: Text | None = None
    parameters: dict[Identifier, RunValue | str | int | float | bool] = {}

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.report is None) == (self.port is None):
            raise ValueError("a delivery needs exactly one of `report` and `port`")
        return self


class DeliveryFormat(Model):
    """File format."""

    type: Literal["csv", "xlsx", "parquet", "pdf-table"]
    options: dict[str, JsonValue] = {}


type Channel = Literal["email", "object_storage", "sftp", "share_folder"]


class DeliverySpec(Model):
    """`deliveries/<name>.delivery.yaml`."""

    id: DeliveryId
    description: Text | None = None
    replaces_distribution: Text | None = None
    source: DeliverySource
    format: DeliveryFormat
    schedule: Schedule
    channel: Channel
    also_channels: list[Channel] = []
    recipients: Annotated[list[Group], Field(min_length=1)]
    naming: Text
    retention: Slug
    owner: Text
    binding_hints: BindingHints = {}


class EffectiveDating(Model):
    """The columns that say when a row applies."""

    from_column: Identifier
    to_column: Identifier


class RefdataSpec(Model):
    """`reference_data/<domain>/<name>.refdata.yaml`."""

    id: ContractId
    description: Text
    contract: ContractId
    key: Annotated[list[Identifier], Field(min_length=1)]
    effective_dating: EffectiveDating | None
    source: Literal["manual", "system", "external"]
    owner: Text
    steward: Text
    update_cadence: Text
    approval: ApprovalRule
    data_file: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*\.csv$")]
