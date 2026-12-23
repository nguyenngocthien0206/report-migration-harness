"""Transform spec (SPEC 5.6) with physical design (31) and modeling patterns (32)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, field_validator, model_validator

from harness.core.artifacts.base import (
    BindingHints,
    ContractId,
    Date,
    Duration,
    Identifier,
    Model,
    Parameter,
    Slug,
    Text,
    TransformId,
)

type Pattern = Literal[
    "select",
    "fact_transaction",
    "fact_periodic_snapshot",
    "fact_accumulating_snapshot",
    "dimension_scd0",
    "dimension_scd1",
    "dimension_scd2",
    "snapshot",
    "bridge",
    "calendar",
]
# Fields each pattern needs besides `sql` (SPEC 32).
PATTERN_FIELDS: dict[str, tuple[str, ...]] = {
    "fact_transaction": ("keys",),
    "fact_periodic_snapshot": ("snapshot_period",),
    "fact_accumulating_snapshot": ("milestones",),
    "dimension_scd0": ("natural_key",),
    "dimension_scd1": ("natural_key",),
    "dimension_scd2": (
        "natural_key",
        "tracked_columns",
        "valid_from",
        "valid_to",
        "is_current",
        "hard_deletes",
    ),
    "snapshot": ("unique_key", "strategy"),
    "bridge": ("keys", "weight"),
    "calendar": ("start", "end", "fiscal_year_start_month", "week_start", "holidays_ref"),
}
# These patterns say themselves what a run changes, without an `incremental` block (Q-091).
KEEPS_STATE = (
    "dimension_scd0",
    "dimension_scd1",
    "dimension_scd2",
    "snapshot",
    "fact_accumulating_snapshot",
)
# Built whole on every run.
BUILT_WHOLE = ("bridge", "calendar")


class TransformOutput(Model):
    """The relation that is built."""

    contract: ContractId | None = None
    name: Identifier


class IncrementalCursor(Model):
    """Which rows an incremental run reads again."""

    column: Identifier
    lookback: Duration | None = None


class Incremental(Model):
    """How an incremental run changes the relation."""

    strategy: Literal["merge", "append", "insert_overwrite"]
    unique_key: list[Identifier] = []
    cursor: IncrementalCursor | None = None


class Partition(Model):
    """One partition column."""

    column: Identifier
    transform: Annotated[str, Field(pattern=r"^(identity|day|month|year|bucket\([1-9]\d*\))$")]


class PhysicalDesign(Model):
    """Neutral physical design. It never changes results. Landing contracts use it too (D-051)."""

    table_format: Literal["native", "iceberg", "delta", "hudi"] | None = None
    file_format: Text | None = None
    compression: Text | None = None
    partition_by: list[Partition] = []
    cluster_by: list[Identifier] = []
    sort_by: list[Identifier] = []
    optional: bool = False


class Physical(PhysicalDesign):
    """Physical design of a transform. A contract names its class in `harness.retentionClass`."""

    retention_class: Slug | None = None


class TransformSpec(Model):
    """`transforms/<layer>/<domain>/<name>.transform.yaml`."""

    id: TransformId
    layer: Literal["staging", "intermediate", "mart"]
    pattern: Pattern = "select"
    mode: Literal["batch", "streaming"] = "batch"
    description: Text
    output: TransformOutput
    inputs: dict[Identifier, ContractId | TransformId] = {}
    sql: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*\.sql$")] | None = None
    materialization: Literal["view", "table", "incremental"]
    incremental: Incremental | None = None
    grain: Annotated[list[Identifier], Field(min_length=1)]
    parameters: dict[Identifier, Parameter] = {}
    physical: Physical | None = None
    unknown_member: Text | int | None = None
    owner: Text
    binding_hints: BindingHints = {}

    # Pattern fields (SPEC 32).
    keys: list[Identifier] | None = None
    snapshot_period: Literal["day", "week", "month", "quarter", "year"] | None = None
    milestones: list[Identifier] | None = None
    natural_key: list[Identifier] | None = None
    tracked_columns: list[Identifier] | None = None
    valid_from: Identifier | None = None
    valid_to: Identifier | None = None
    is_current: Identifier | None = None
    hard_deletes: Literal["ignore", "close"] | None = None
    unique_key: list[Identifier] | None = None
    strategy: Literal["timestamp", "check"] | None = None
    updated_at: Identifier | None = None
    check_columns: list[Identifier] | None = None
    weight: Identifier | None = None
    start: Date | None = None
    end: Date | None = None
    fiscal_year_start_month: Annotated[int, Field(ge=1, le=12)] | None = None
    week_start: Literal["monday", "sunday"] | None = None
    holidays_ref: ContractId | None = None

    @field_validator("mode")
    @classmethod
    def _streaming_is_reserved(cls, value: str) -> str:
        if value == "streaming":
            raise ValueError("`mode: streaming` is not supported in this phase (SPEC 32)")
        return value

    @model_validator(mode="after")
    def _layer_is_everywhere(self) -> Self:
        if self.id.split(".")[1] != self.layer:
            raise ValueError(f"layer is `{self.layer}`, but the id is `{self.id}`")
        contract = self.output.contract
        if self.layer == "mart" and contract is None:
            raise ValueError("a mart needs `output.contract`")
        allowed = ("mart",) if self.layer == "mart" else ("in", "ref")
        if contract and contract.split(".")[0] not in allowed:
            names = " or ".join(f"`{name}.*`" for name in allowed)
            raise ValueError(f"a {self.layer} transform builds {names} contracts, not `{contract}`")
        return self

    @model_validator(mode="after")
    def _incremental_block_matches_materialization(self) -> Self:
        if (self.materialization == "incremental") != (self.incremental is not None):
            raise ValueError(
                "`incremental` goes with `materialization: incremental`: set both or neither"
            )
        return self

    @model_validator(mode="after")
    def _pattern_decides_what_a_run_changes(self) -> Self:
        if self.pattern in KEEPS_STATE and self.materialization != "table":
            raise ValueError(
                f"pattern `{self.pattern}` needs `materialization: table`: the pattern itself says "
                "what a run changes"
            )
        if self.pattern in BUILT_WHOLE and self.materialization == "incremental":
            raise ValueError(f"pattern `{self.pattern}` is built whole, never `incremental`")
        return self

    @model_validator(mode="after")
    def _calendar_is_generated(self) -> Self:
        if self.pattern != "calendar":
            return self
        if self.sql is not None or self.inputs:
            raise ValueError("pattern `calendar` is generated: it takes no `sql` and no `inputs`")
        if self.start and self.end and self.start > self.end:
            raise ValueError(f"the calendar starts on {self.start}, after its end {self.end}")
        return self

    @model_validator(mode="after")
    def _pattern_has_its_fields(self) -> Self:
        needed = PATTERN_FIELDS.get(self.pattern, ())
        if self.pattern != "calendar":
            needed = ("sql", "inputs", *needed)
        if self.pattern == "snapshot" and self.strategy is not None:
            needed = (
                *needed,
                "updated_at" if self.strategy == "timestamp" else "check_columns",
            )
        missing = [name for name in needed if getattr(self, name) in (None, [], {})]
        if missing:
            raise ValueError(f"pattern `{self.pattern}` needs {', '.join(missing)}")
        return self

    @model_validator(mode="after")
    def _no_fields_of_other_patterns(self) -> Self:
        known = {name for names in PATTERN_FIELDS.values() for name in names}
        known |= {"updated_at", "check_columns"}
        allowed = set(PATTERN_FIELDS.get(self.pattern, ()))
        if self.pattern == "snapshot":
            allowed |= {"updated_at", "check_columns"}
        extra = sorted(name for name in known - allowed if getattr(self, name) is not None)
        if extra:
            raise ValueError(f"pattern `{self.pattern}` does not use {', '.join(extra)}")
        return self
