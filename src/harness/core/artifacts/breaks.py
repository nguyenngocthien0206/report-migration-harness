"""A reconciliation break as the break store keeps it (SPEC 25.4)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from harness.core.artifacts.base import DateTime, Level, Model, ReconId, Role, Text

type BreakStatus = Literal["open", "investigating", "explained", "resolved", "accepted"]
type RootCause = Literal[
    "timing",
    "filter",
    "mapping",
    "source_data_quality",
    "ingestion_gap",
    "transformation_bug",
    "legacy_bug",
    "control_figure_error",
    "other",
]


class Acceptance(Model):
    """One person who accepts a break, in one role."""

    role: Role
    principal: Text
    at: DateTime


class Break(Model):
    """One partition and measure that did not tie out. Values are text, or `***`.

    `opened_at` starts the clock of the SLA: it moves when a break comes back, `first_seen` does
    not. `approvals` holds the roles that said yes while others are still missing.
    """

    id: Annotated[str, Field(pattern=r"^brk-[0-9a-f]{12}$")]
    recon_id: ReconId
    env: Text
    partition: dict[str, str | None]
    measure: Text
    severity: Level
    left: str | None
    right: str | None
    diff: str | None
    unexplained: str | None
    fingerprint: Text
    first_seen: DateTime
    opened_at: DateTime
    last_seen: DateTime
    occurrences: Annotated[int, Field(ge=1)]
    status: BreakStatus
    root_cause: RootCause | None = None
    detail: str = ""
    owner: Text
    resolution: Text | None = None
    linked_incident: Text | None = None
    accepted_by: list[Acceptance] = []
    approvals: list[Acceptance] = []
