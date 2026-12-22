"""The inventory of legacy objects and the migration plan (SPEC 6.1)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from harness.core.artifacts.base import Date, Identifier, Level, MigrationId, Model, Sha256, Text
from harness.core.artifacts.legacy import Complexity

type Role = Literal["export", "etl", "helper"]
type Recommendation = Annotated[
    str, StringConstraints(pattern=r"^(migrate|retire|absorb|merge-with:\S.*)$")
]
type Count = Annotated[int, Field(ge=0)]


class InventorySource(Model):
    """Where the definitions came from. `connection` is set for a live scan."""

    kind: Literal["sqlserver"]
    mode: Literal["files", "live"]
    connection: Identifier | None


class AgentJob(Model):
    """A job step that runs the object."""

    job: Text
    step: Text
    schedule: Text | None
    enabled: bool


class InventoryObject(Model):
    """One view, procedure or function. Unknown usage is null, which is not zero."""

    object: Text
    type: Literal["view", "procedure", "function"]
    role: Role
    recommendation: Recommendation
    reason: Text
    executions_180d: Count | None
    last_executed_on: Date | None
    last_executed_by: Text | None
    jobs: list[AgentJob]
    result_sets: Count
    reads: list[Text]
    writes: list[Text]
    depends_on: list[Text]
    upstream_chain: list[Text]
    complexity: Complexity
    parse_status: Literal["complete", "partial"]
    needs_human_review: bool
    review: list[Text]
    definition_sha256: Sha256


class WorkbookLink(Model):
    """An export object that a workbook reads, and how the scan knows it (SPEC 6.1)."""

    object: Text
    method: Literal["query_text", "sheet_name", "column_set_match"]
    confidence: Annotated[float, Field(ge=0, le=1)]


class InventoryWorkbook(Model):
    """One scanned workbook. `logic_items` count its business logic items."""

    file: Text
    sha256: Sha256
    format: Literal["xlsx", "xlsm", "xls"]
    modified_on: Date | None
    vba_detected: bool
    logic_items: Count
    links: list[WorkbookLink]


class Inventory(Model):
    """`inventory/inventory.yaml`."""

    source: InventorySource
    workbooks: Literal["not_scanned"] | list[InventoryWorkbook]
    warnings: list[Text]
    objects: list[InventoryObject]


class RoleOverride(Model):
    """A person decided that an object is an export (`--treat-as-export`)."""

    object: Text
    role: Literal["export"]
    by: Annotated[str, StringConstraints(pattern=r"^[^:\s][^:]*$")]  # never `agent:<name>`
    reason: Text


class PlanEntry(Model):
    """One export dataset. A person fills the fields that are null."""

    object: Text
    dataset: Count
    rank: Annotated[int, Field(ge=1)]
    score: Annotated[int | float, Field(ge=0)]
    executions_180d: Count | None
    complexity: int | float
    upstream: list[Text]
    id: MigrationId | None
    system: Identifier | None
    title: Text | None
    pack: Text | None
    owner: Text | None
    reviewers: list[Text] | None
    priority: Level | None
    regulatory: bool | None


class ParkedEntry(Model):
    """What people wrote for a dataset that the last scan did not plan. It comes back later."""

    object: Text
    dataset: Count
    id: MigrationId | None
    system: Identifier | None
    title: Text | None
    pack: Text | None
    owner: Text | None
    reviewers: list[Text] | None
    priority: Level | None
    regulatory: bool | None


class NotMigrated(Model):
    """An object without a migration of its own, and why."""

    object: Text
    recommendation: Recommendation
    reason: Text


class Plan(Model):
    """`inventory/plan.yaml`."""

    overrides: list[RoleOverride]
    migrations: list[PlanEntry]
    not_migrated: list[NotMigrated]
    parked: list[ParkedEntry] = []
