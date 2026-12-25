"""Packs, metrics and fixtures (SPEC 15), standards rules and waivers (14)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import (
    ContractId,
    Date,
    Duration,
    FindingSeverity,
    Identifier,
    MigrationId,
    Model,
    Parameter,
    ProductId,
    Slug,
    Text,
    Tolerance,
    Version,
)


class Bilingual(Model):
    """The same text in English and Vietnamese."""

    en: Text
    vi: Text


class Maintainer(Model):
    """Who looks after a pack."""

    name: Text
    email: Text
    role: Text


class PackRequires(Model):
    """Versions a pack was written for."""

    harness: Text
    odcs: Text | None = None
    odps: Text | None = None
    ossie: Text | None = None


class PackDependency(Model):
    """Another pack, with a version range."""

    name: Slug
    version: Text


class PackProvides(Model):
    """What a pack contains."""

    glossary_terms: Annotated[int, Field(ge=0)] = 0
    metrics: list[Identifier] = []
    reference_contracts: list[Identifier] = []
    checks: list[Identifier] = []
    parity_profiles: list[Identifier] = []
    source_systems: list[Identifier] = []
    skills: list[Slug] = []
    evals: list[MigrationId] = []


class Pack(Model):
    """`packs/<name>/pack.yaml`."""

    name: Slug
    version: Version
    status: Literal["stable", "beta", "skeleton"]
    industry: Identifier
    # Prefix of the ids of the pack's migrations; PCK-001 requires it with evals (D-053).
    id_prefix: Annotated[str, Field(pattern=r"^[A-Z]{2,5}$")] | None = None
    description: Bilingual
    maintainers: Annotated[list[Maintainer], Field(min_length=1)]
    license: Text
    requires: PackRequires
    depends_on: list[PackDependency] = []
    provides: PackProvides


class Measure(Model):
    """An aggregation over the reference entity."""

    agg: Literal["sum", "count", "count_distinct", "avg", "min", "max"]
    expr: Text


class Rounding(Model):
    """When and how the result is rounded."""

    decimals: Annotated[int, Field(ge=0)]
    apply: Literal["after_aggregation"]


type CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class CurrencyConversion(Model):
    """How a metric brings its amounts into one currency (Q-121).

    `entity` is a reference entity of the pack with the columns `rate_date`, `from_currency`,
    `to_currency`, `rate_type` and `rate`: the units of `to_currency` for one unit of
    `from_currency`. `rate_date` says which rate an amount takes, from the time dimension of its
    metric: that of its day, or that of the first day of its month.
    """

    to: CurrencyCode
    entity: Identifier
    rate_type: Text
    rate_date: Literal["month_start", "day"]


class MetricCurrency(Model):
    """The currency of the amounts a metric adds: a column of its entity, or one fixed code."""

    column: Identifier | None = None
    const: CurrencyCode | None = None
    convert: CurrencyConversion | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        if (self.column is None) == (self.const is None):
            raise ValueError("give either `column` or `const`")
        return self


class MetricMonitoring(Model):
    """Hints for the KPI drift monitor."""

    kpi_drift_max_relative_change: Annotated[int | float, Field(gt=0)]


type Grain = Literal["day", "week", "month", "quarter", "year"]


class Metric(Model):
    """`packs/<pack>/metrics/<id>.yaml`: the canonical, tool-neutral definition (D-004)."""

    id: Identifier
    version: Version
    type: Literal["simple", "ratio", "derived", "cumulative"]
    entity: Identifier | None = None
    name_en: Text
    name_vi: Text
    description_en: Text
    description_vi: Text
    measure: Measure | None = None
    filters: list[Text] = []
    numerator: Identifier | None = None
    denominator: Identifier | None = None
    expression: Text | None = None
    window: Duration | None = None
    rounding: Rounding | None = None
    time_dimension: Identifier | None = None
    grain: Grain
    unit: Text
    currency: MetricCurrency | None = None  # Q-051
    edge_cases: list[Text]
    parameters: dict[Identifier, Parameter] = {}
    fixtures: list[Text]
    synonyms_en: list[Text]
    synonyms_vi: list[Text]
    owner_sme: Text
    monitoring: MetricMonitoring | None = None

    @model_validator(mode="after")
    def _type_has_its_fields(self) -> Self:
        if self.type in {"simple", "cumulative"} and not (self.entity and self.measure):
            raise ValueError(f"a `{self.type}` metric needs `entity` and `measure`")
        if self.type == "ratio" and not (self.numerator and self.denominator):
            raise ValueError("a `ratio` metric needs `numerator` and `denominator`")
        if self.type == "derived" and not self.expression:
            raise ValueError("a `derived` metric needs `expression`")
        return self


class FixtureTolerance(Model):
    """Allowed distance from the expected value."""

    abs: Tolerance = 0
    rel: Tolerance = 0


type Row = dict[Identifier, JsonValue]


class MetricFixture(Model):
    """`packs/<pack>/metrics/fixtures/<metric>/<case>.yaml`."""

    description: Text
    inputs: Annotated[dict[Identifier, list[Row]], Field(min_length=1)]
    expected: list[Row]
    tolerance: FixtureTolerance


# An artifact kind, or one kind of contract or product.
type AppliesTo = Literal[
    "odcs:sys",
    "odcs:land",
    "odcs:in",
    "odcs:legacy",
    "odcs:mart",
    "odcs:ref",
    "odps:legacy",
    "odps:target",
    "manifest",
    "ingest",
    "transform",
    "canonical_sql",
    "pipeline",
    "recon",
    "monitor",
    "delivery",
    "report",
    "refdata",
    "metric",
    "pack",
    "config",
    "policy",
    "platform_profile",
    "resources",
    "control_figure",
    "signoff",
    "bundle",
    "workbook_bundle",
    "codeowners",
    "analysis",
    "docs",
    "generated",
    "project",
]
type RuleId = Annotated[str, Field(pattern=r"^[A-Z]{3}-\d{3}$")]


class Rule(Model):
    """One organization rule."""

    id: RuleId
    title: Text
    severity: FindingSeverity
    applies_to: Annotated[list[AppliesTo], Field(min_length=1)]
    layer: Annotated[str, Field(pattern=r"^(org|core|pack:[a-z0-9-]+)$")]
    params: dict[Identifier, JsonValue] = {}
    message: Text
    fix_hint: Text
    rationale: Text


class RuleFile(Model):
    """`standards/rules/<topic>.yaml`."""

    version: Version
    rules: Annotated[list[Rule], Field(min_length=1)]


class Waiver(Model):
    """A temporary exception to one rule for one artifact, or one column after `#`."""

    id: Annotated[str, Field(pattern=r"^WVR-\d{4}$")]
    rule: RuleId
    target: Text
    reason: Text
    approved_by: Text
    expires: Date


class WaiverFile(Model):
    """`standards/waivers.yaml`."""

    version: Version
    waivers: list[Waiver]


class StandardsFile(Model):
    """`standards/standards.yaml`: the version of the org rule set, kept in evidence (SPEC 5.10)."""

    version: Version
    name: Text


class ConformedDimension(Model):
    """A dimension shared by several products."""

    dimension: Identifier
    product: ProductId
    contract: ContractId


class ConformedDimensions(Model):
    """`catalog/conformed_dimensions.yaml`."""

    dimensions: list[ConformedDimension]
