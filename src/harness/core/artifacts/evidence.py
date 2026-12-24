"""Verification evidence `migrations/*/evidence/summary.json` (SPEC 5.10)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from harness.core.artifacts.base import (
    DateTime,
    FindingSeverity,
    Identifier,
    MigrationId,
    Model,
    Number,
    PrefixedSha256,
    ReconId,
    Sha256,
    Slug,
    Text,
    Version,
)

type StepId = Literal[
    "V1",
    "V2",
    "V3",
    "V4",
    "V5",
    "V5b",
    "V6",
    "V7",
    "V8",
    "V9",
    "V10",
    "V11",
    "V12",
    "V13",
    "V14",
]
type Count = Annotated[int, Field(ge=0)]


class PackVersion(Model):
    """A pack as it was used."""

    version: Version
    sha256: Sha256


class BindingVersion(Model):
    """A binding with the versions of its tools."""

    layer: Identifier
    name: Identifier
    version: Version
    tools: dict[str, Text] = {}


class Versions(Model):
    """Everything that could change the result."""

    standards: Version
    packs: dict[Slug, PackVersion]
    contracts: dict[str, Version]
    platform_profiles: dict[Identifier, Version]
    bindings: list[BindingVersion]


class Hashes(Model):
    """Hashes of what went in and what was rendered."""

    oracle: PrefixedSha256
    inputs: PrefixedSha256
    rendered: PrefixedSha256


class StepFinding(Model):
    """A finding of one step."""

    rule: Text
    severity: FindingSeverity
    message: Text
    hint: str = ""
    location: str = ""


class Step(Model):
    """One verification step (SPEC 11)."""

    id: StepId
    name: Text
    status: Literal["pass", "fail", "skipped"]
    duration_ms: Count
    findings: list[StepFinding]
    artifacts: list[Text] = []
    note: Text | None = None


class TotalPair(Model):
    """One total on both sides."""

    legacy: Number | None
    target: Number | None


class ParityResult(Model):
    """Result of one parity case."""

    name: Identifier
    oracle_mode: Literal["live", "emulated", "snapshot", "workbook_snapshot"]
    legacy_rows: Count
    target_rows: Count
    matched: Count
    missing_in_target: Count
    missing_in_legacy: Count
    measure_failures: Count
    accepted_applied: Count
    totals: dict[str, TotalPair]


class ParitySummary(Model):
    """Results of all cases."""

    cases: list[ParityResult]


class ReconOutcome(Model):
    """Result of one reconciliation in the sandbox."""

    id: ReconId
    level: Literal["L0", "L1", "L2", "L4"]
    passed: bool
    compared: Count
    failed: Count


class ReconSummary(Model):
    """Every reconciliation of V13. The breaks of an environment are not here."""

    recons: list[ReconOutcome]


class Evidence(Model):
    """One verification run."""

    harness_version: Version
    run_id: Text
    git_sha: Annotated[str, Field(pattern=r"^[0-9a-f]{7,40}$")]
    started_at: DateTime
    finished_at: DateTime
    migration: MigrationId
    platform: Identifier
    reference_engine: Identifier
    status: Literal["pass", "fail"]
    versions: Versions
    hashes: Hashes
    steps: Annotated[list[Step], Field(min_length=1)]
    parity: ParitySummary
    reconciliation: ReconSummary | None = None
