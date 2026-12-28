"""Migration manifest with its parity block (SPEC 5.3, 5.8, 34.2, 39) and waves (27.2)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import (
    ContractId,
    Date,
    DateTime,
    DeliveryId,
    Group,
    Identifier,
    Level,
    MigrationId,
    Model,
    Number,
    PrefixedSha256,
    ProductId,
    ReconId,
    ReportId,
    Sha256,
    Slug,
    Text,
    Tolerance,
    TransformId,
)

type State = Literal[
    "inventoried",
    "extracted",
    "analyzed",
    "ingestion_ready",
    "specified",
    "implemented",
    "verified",
    "uat",
    "approved",
    "shadow",
    "cut_over",
    "retired",
    "blocked",
    "retire_without_migration",
]
# The main path, in order. `blocked` and `retire_without_migration` can be entered from any state.
STATES: tuple[str, ...] = (
    "inventoried",
    "extracted",
    "analyzed",
    "ingestion_ready",
    "specified",
    "implemented",
    "verified",
    "uat",
    "approved",
    "shadow",
    "cut_over",
    "retired",
)
# The state from which a manifest field is required (SPEC 5.3, D-050).
REQUIRED_FROM: dict[str, tuple[str, ...]] = {
    "extracted": ("legacy.bundle",),
    "analyzed": ("legacy.contract", "legacy.oracle.mode", "presentation", "distribution"),
    "ingestion_ready": ("ingestion", "transforms", "target.inputs"),
    "specified": (
        "target.product",
        "target.contract",
        "target.platforms",
        "parity",
        "reconciliations",
        "accepted_differences",
    ),
    "implemented": ("target.transform",),
    "uat": ("uat.cases",),
}
MAY_BE_EMPTY = ("distribution", "accepted_differences")
type LegacyTool = Literal[
    "sqlserver_object",
    "ssrs",
    "crystal",
    "oracle_reports",
    "bo",
    "cognos",
    "microstrategy",
    "access",
    "manual",
]


class MissingFieldsError(ValueError):
    """Fields that the state needs. Lint reports each message on its own."""

    def __init__(self, messages: list[str]) -> None:
        super().__init__("; ".join(messages))
        self.messages = messages


def missing_fields(data: dict[str, Any], state: str) -> list[str]:
    """Return a message for each field that a manifest needs in a state and does not have."""
    found = []
    for since, fields in REQUIRED_FROM.items():
        if STATES.index(state) < STATES.index(since):
            continue
        for field in fields:
            value: Any = data
            for name in field.split("."):
                value = value.get(name) if isinstance(value, dict) else None
            if value is None or (not value and field not in MAY_BE_EMPTY):
                found.append(f"`{field}` is required from state `{since}`")
    return found


class HistoryEntry(Model):
    """One state change. The history is append-only."""

    from_: State | None = Field(alias="from")
    to: State
    at: DateTime
    by: Text
    oracle_hash: PrefixedSha256 | None = None
    signoff: Text | None = None
    note: Text | None = None


class UpstreamObject(Model):
    """An ETL procedure or helper in the lineage chain, with its migration decision."""

    object: Text
    decision: Literal["transform", "ingest_output", "drop"]
    target_ref: Text | None = None
    note: Text | None = None


class WorkbookSnapshot(Model):
    """Exported data found inside a workbook, usable as an oracle (6.6)."""

    sheet: Text
    range: Text
    as_of: Date
    gating: bool = False


class Oracle(Model):
    """Where the legacy numbers come from (6.6).

    `deduplicate` lists the result columns by which the report removes repeated rows outside SQL,
    like "Remove duplicates" in Excel (Q-122).
    """

    mode: Literal["live", "emulated", "snapshot", "workbook_snapshot"]
    snapshot: Text | None = None
    sha256: Sha256 | None = None
    emulation: Text | None = None
    postfilter: Text | None = None
    deduplicate: Annotated[list[Text], Field(min_length=1)] | None = None
    workbook_snapshot: WorkbookSnapshot | None = None

    @model_validator(mode="after")
    def _mode_has_its_fields(self) -> Self:
        if self.mode == "snapshot" and not (self.snapshot and self.sha256):
            raise ValueError("mode `snapshot` needs both `snapshot` and `sha256`")
        if self.mode == "workbook_snapshot" and self.workbook_snapshot is None:
            raise ValueError("mode `workbook_snapshot` needs the `workbook_snapshot` block")
        return self


class Legacy(Model):
    """The legacy object that is migrated."""

    system: Identifier
    tool: LegacyTool
    object: Text
    dataset: int | Text
    bundle: Text | None = None
    contract: ContractId | None = None
    workbooks: list[Text] = []
    upstream: list[UpstreamObject] = []
    oracle: Oracle | None = None


class Target(Model):
    """What replaces the legacy object."""

    product: ProductId | None = None
    contract: ContractId | None = None
    transform: TransformId | None = None
    inputs: list[ContractId] = []
    platforms: list[Identifier] = []


class ParityMeasure(Model):
    """One compared measure."""

    column: Identifier
    legacy_expr: Text | None = None
    abs_tolerance: Tolerance = 0
    rel_tolerance: Tolerance = 0
    reason: Text | None = None


class Normalize(Model):
    """Value normalization before comparing."""

    trim_strings: bool = False
    case_insensitive_keys: bool = False
    null_equals_empty: bool = False


class ParityCase(Model):
    """One parameter set or period to compare."""

    name: Identifier
    legacy_params: dict[str, JsonValue] = {}
    legacy_filter: Text | None = None
    target_filter: Text | None = None


class Parity(Model):
    """How the new report is compared with the old one."""

    profile: Annotated[str, Field(pattern=r"^[a-z0-9-]+/[a-z0-9_]+$")]
    keys: Annotated[dict[str, Identifier], Field(min_length=1)]
    measures: Annotated[dict[str, ParityMeasure], Field(min_length=1)]
    attributes: dict[str, Identifier] = {}
    normalize: Normalize = Normalize()
    cases: Annotated[list[ParityCase], Field(min_length=1)]
    max_key_mismatch: Annotated[int, Field(ge=0)] = 0
    max_rows: Annotated[int, Field(gt=0)] = 200_000
    fail_on_total: bool = False


class ExpectedDifference(Model):
    """The exact values an accepted difference covers."""

    legacy: Number | None
    target: Number | None


class AcceptedDifference(Model):
    """A difference that a human accepted."""

    case: Identifier
    key: Annotated[dict[str, JsonValue], Field(min_length=1)]
    measure: Text
    expected: ExpectedDifference | None = None
    reason: Text
    approved_by: Text
    approved_on: Date


class WorkbookRange(Model):
    """Cells of a sheet. The first row holds the column names."""

    sheet: Text
    area: Annotated[str, Field(pattern=r"^[A-Z]+[0-9]+:[A-Z]+[0-9]+$")]


class ReportParity(Model):
    """Numbers that users saw in a workbook, against a block of the new report (V14, Q-130).

    `keys` and `values` lead from a column or pivot field of the workbook to a field of the block.
    `sheet` is that of the pivot, for a workbook with two pivots of one name. `omitted` gives the
    reason for each named column of the sheet that is not compared. A comparison that does not gate
    needs a `reason`.
    """

    name: Identifier
    report: ReportId
    block: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*/[a-z][a-z0-9_]*$")]
    workbook: Text
    pivot: Text | None = None
    sheet: Text | None = None
    range: WorkbookRange | None = None
    parameters: dict[Identifier, JsonValue] = {}
    keys: Annotated[dict[Text, Identifier], Field(min_length=1)]
    values: Annotated[dict[Text, Identifier], Field(min_length=1)]
    omitted: dict[Text, Text] = {}
    gating: bool = True
    reason: Text | None = None

    @model_validator(mode="after")
    def _one_place(self) -> Self:
        if (self.pivot is None) == (self.range is None):
            raise ValueError("give exactly one of `pivot` and `range`")
        if self.sheet is not None and self.pivot is None:
            raise ValueError("`sheet` belongs to a `pivot`; a range names its own")
        if self.omitted and self.range is None:
            raise ValueError("`omitted` belongs to a `range`; a pivot is compared as a whole")
        if both := sorted(set(self.omitted) & {*self.keys, *self.values}):
            raise ValueError(f"`{both[0]}` is compared and in `omitted`")
        if not self.gating and self.reason is None:
            raise ValueError("`gating: false` needs a `reason`")
        return self


class Persona(Model):
    """A user whose row-level view is verified (V10)."""

    name: Identifier
    params: dict[str, JsonValue] = {}
    target_filter: Text | None = None


class Security(Model):
    """Row-level access to verify."""

    personas: list[Persona] = []


class Budget(Model):
    """Performance budget on one platform."""

    max_seconds: Annotated[int | float, Field(gt=0)] | None = None
    max_bytes_scanned: Annotated[int, Field(gt=0)] | None = None


class UatCase(Model):
    """A side-by-side case chosen by the business (27.3)."""

    name: Identifier
    report_params: dict[str, JsonValue] = {}
    compare_with: Literal["oracle", "workbook_snapshot"]
    persona: Identifier | None = None


class Uat(Model):
    """User acceptance test cases."""

    cases: list[UatCase] = []


class PresentationItem(Model):
    """What happens to one object or workbook item (39)."""

    ref: Text
    disposition: Literal["mart", "refdata", "semantic", "parameter", "report", "drop"]
    target_ref: Text | None = None
    note: Text | None = None


class DistributionEntry(Model):
    """How the old output reached people (34.2)."""

    id: Annotated[str, Field(pattern=r"^[A-Z]{2,5}-\d{3,}#[a-z0-9-]+$")]
    who_ran: Text
    cadence: Text
    parameters: Text | None = None
    file_naming: Text | None = None
    channel: Literal["email", "object_storage", "sftp", "share_folder"]
    audience_groups: Annotated[list[Group], Field(min_length=1)]
    evidence: list[Text] = []
    disposition: Literal["delivery", "retire"] | None = None
    delivery: DeliveryId | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def _delivery_is_named(self) -> Self:
        if (self.disposition == "delivery") != (self.delivery is not None):
            raise ValueError("`delivery` goes with `disposition: delivery`: set both or neither")
        return self


class Manifest(Model):
    """`migrations/<ID>-<slug>/migration.yaml`."""

    id: MigrationId
    title: Text
    pack: Slug
    owner: Text
    reviewers: Annotated[list[Text], Field(min_length=1)]
    priority: Level
    regulatory: bool
    status: State
    history: Annotated[list[HistoryEntry], Field(min_length=1)]
    legacy: Legacy
    ingestion: list[Text] = []
    transforms: list[Text] = []
    reconciliations: list[ReconId] = []
    target: Target = Target()
    parity: Parity | None = None
    security: Security = Security()
    performance: dict[Identifier, Budget] = {}
    uat: Uat = Uat()
    presentation: list[PresentationItem] = []
    reports: list[Text] = []
    report_parity: list[ReportParity] = []
    deliveries: list[Text] = []
    distribution: list[DistributionEntry] | None = None
    accepted_differences: list[AcceptedDifference] | None = None

    @model_validator(mode="after")
    def _history_leads_to_status(self) -> Self:
        previous = None
        for number, entry in enumerate(self.history):
            if entry.from_ != previous:
                raise ValueError(
                    f"history entry {number + 1} starts from `{entry.from_}`, "
                    f"but the state before it is `{previous}`"
                )
            previous = entry.to
        if previous != self.status:
            raise ValueError(f"status is `{self.status}`, but the history ends at `{previous}`")
        return self

    @model_validator(mode="after")
    def _later_states_need_more(self) -> Self:
        # Extra states such as `blocked` keep the needs of the last state on the main path.
        main = [entry.to for entry in self.history if entry.to in STATES]
        missing = missing_fields(self.model_dump(), main[-1]) if main else []
        if missing:
            raise MissingFieldsError(missing)
        return self

    @model_validator(mode="after")
    def _used_snapshot_is_described(self) -> Self:
        used = any(case.compare_with == "workbook_snapshot" for case in self.uat.cases)
        oracle = self.legacy.oracle
        if used and (oracle is None or oracle.workbook_snapshot is None):
            raise ValueError(
                "a UAT case compares with `workbook_snapshot`, "
                "so `legacy.oracle.workbook_snapshot` is required"
            )
        return self


class Wave(Model):
    """`waves/<wave>.yaml`: migrations that are signed off and promoted together."""

    id: Slug
    title: Text
    owner: Text
    migrations: Annotated[list[MigrationId], Field(min_length=1)]
    target_date: Date | None = None
    note: Text | None = None
