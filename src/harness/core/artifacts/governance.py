"""Roles, approvals, policies and sign-off records (SPEC 26, 27, 36, 37)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from harness.core.artifacts.base import (
    AccessPolicyId,
    ApprovalRule,
    ContractId,
    Date,
    DateTime,
    Gate,
    Identifier,
    MigrationId,
    Model,
    PortRef,
    Reader,
    Role,
    Sha256,
    Slug,
    Text,
)

type Profile = Literal["solo", "enterprise"]
# Approval roles map to forge accounts or teams. An agent is never one (SPEC 26.1).
type Principal = Annotated[str, StringConstraints(pattern=r"^@[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?$")]


class Forge(Model):
    """Where the code is hosted."""

    type: Literal["github"]
    org: Text | None = None
    account: Text | None = None
    plan_required: Text | None = None


class Roles(Model):
    """`governance/roles.yaml`: domain to role to principals. `*` means every domain or role."""

    profile: Profile
    forge: Forge
    min_team_members: Annotated[int, Field(ge=1)] = 1
    roles: Annotated[
        dict[
            Identifier | Literal["*"],
            dict[Role | Literal["*"], Annotated[list[Principal], Field(min_length=1)]],
        ],
        Field(min_length=1),
    ]


class PrincipalEntry(Model):
    """One person, known on the forge and in the company."""

    github: Text
    email: Text
    org_unit: Text
    employee_id_sha256: Sha256


class PrincipalReview(Model):
    """When the map was last checked."""

    cadence: Text
    last_reviewed: Date
    reviewer_role: Role


class Principals(Model):
    """`governance/principals.yaml`."""

    principals: list[PrincipalEntry]
    review: PrincipalReview


type ArtifactType = Literal[
    "contract_sys",
    "contract_land",
    "contract_in",
    "contract_legacy",
    "contract_mart",
    "contract_ref",
    "ingestion_spec",
    "transform_staging",
    "transform_intermediate",
    "transform_mart",
    "recon_spec",
    "control_figure",
    "accepted_difference",
    "waiver",
    "policy",
    "pack",
    "platform_profile",
    "binding",
    "reference_data",
    "delivery",
    "report",
]


class GateRules(Model):
    """Who signs each gate. Every gate is listed."""

    G1: ApprovalRule
    G2: ApprovalRule
    G3: ApprovalRule
    G4: ApprovalRule
    G5: ApprovalRule
    G6: ApprovalRule


class BreakGlass(Model):
    """Emergency approval (SGN-003)."""

    role: Role
    post_hoc_review_business_days: Annotated[int, Field(gt=0)]


class SeparationOfDuties(Model):
    """Rules that hold for every approval."""

    author_cannot_approve: bool
    agents_never_approve: Literal[True]
    min_distinct_humans_per_gate: Annotated[int, Field(ge=1)]
    break_glass: BreakGlass | None = None
    regulatory_distinct_approvers: list[
        Annotated[list[Gate], Field(min_length=2, max_length=2)]
    ] = []


class ApprovalMatrix(Model):
    """`governance/approval_matrix.yaml`."""

    gates: GateRules
    artifacts: dict[ArtifactType, ApprovalRule]
    separation_of_duties: SeparationOfDuties


class LegalHold(Model):
    """Data that must not be purged."""

    id: Slug
    contract: ContractId
    partition: Text | None = None
    reason: Text
    from_: Date = Field(alias="from")
    until: Date | None = None


class LegalHolds(Model):
    """`governance/legal_holds.yaml`."""

    holds: list[LegalHold]


class Policy(Model):
    """Every policy has an owner and a review date (GOV-003)."""

    owner: Text
    review_date: Date


class ClassificationLevel(Model):
    """One level of sensitivity."""

    name: Identifier
    masking: Literal["none", "hash", "partial", "redact"]
    unmasked_for: list[Role] = []


class ClassificationPolicy(Policy):
    """`policies/classification.yaml`. Levels go from least to most sensitive."""

    levels: Annotated[list[ClassificationLevel], Field(min_length=1)]


class AccessRule(Model):
    """Who may read an output port."""

    id: AccessPolicyId
    description: Text
    ports: list[PortRef]
    readers: Annotated[list[Reader], Field(min_length=1)]
    max_classification: Identifier
    row_filter: Text | None = None
    purposes: list[Identifier] = []


class AccessPolicy(Policy):
    """`policies/access.yaml`."""

    policies: list[AccessRule]


type KeepFor = Annotated[str, StringConstraints(pattern=r"^[1-9]\d*(d|w|m|y)$")]


class RetentionClass(Model):
    """How long data is kept."""

    class_: Slug = Field(alias="class")
    description: Text | None = None
    keep_for: KeepFor | None
    archive_after: KeepFor | None = None
    archive_location_ref: Identifier | None = None
    purge: bool
    time_travel_days: Annotated[int, Field(ge=0)] | None = None
    legal_hold_allowed: bool = False


class RetentionPolicy(Policy):
    """`policies/retention.yaml`."""

    classes: Annotated[list[RetentionClass], Field(min_length=1)]


class ResidencyPolicy(Policy):
    """`policies/residency.yaml`: regions per classification, `*` for any."""

    allowed_regions: dict[Identifier, list[Text]]


class LlmProvider(Model):
    """A provider that may receive prompts."""

    provider: Slug
    regions: Annotated[list[Text], Field(min_length=1)]


class AgentLogging(Model):
    """What is logged when an agent works."""

    prompts: bool
    responses: bool
    tool_calls: bool


class AiUsagePolicy(Policy):
    """`policies/ai_usage.yaml`."""

    max_unmasked_classification: Identifier
    environments_allowed_for_agents: list[Identifier]
    mcp_tools_allowed_by_env: dict[Identifier, list[Text]]
    llm_providers_allowed: list[LlmProvider]
    logging: AgentLogging
    retention_class: Slug


type Bump = Literal["major", "minor", "patch"]


class Semver(Model):
    """Which version part each kind of change raises."""

    breaking: Bump
    additive: Bump
    fix: Bump


class BreakSla(Model):
    """Hours to resolve a break, by severity."""

    critical: Annotated[int, Field(gt=0)]
    high: Annotated[int, Field(gt=0)]
    medium: Annotated[int, Field(gt=0)]
    low: Annotated[int, Field(gt=0)]


class FreezeWindow(Model):
    """Days without changes."""

    name: Identifier
    from_: Date = Field(alias="from")
    to: Date


type Ratio = Annotated[int | float, Field(gt=0, le=1)]


class SloDefaults(Model):
    """Service level objectives of ports that set none (29.5)."""

    freshness: Ratio
    successful_build: Ratio
    quality_pass_rate: Ratio


class ChangePolicy(Policy):
    """`policies/change.yaml`."""

    semver: Semver
    deprecation_days: Annotated[int, Field(ge=0)]
    consumer_notice_days: Annotated[int, Field(ge=0)]
    break_sla_hours: BreakSla
    freeze_windows: list[FreezeWindow] = []
    slo_defaults: SloDefaults


class Purpose(Model):
    """A reason to use personal data."""

    id: Identifier
    description: Text
    lawful_basis_refs: list[Text] = []


class PurposesPolicy(Policy):
    """`policies/purposes.yaml`."""

    purposes: list[Purpose]


class Condition(Model):
    """Something to finish before the next gate."""

    id: Text
    text: Text
    due: Date
    closed_at: DateTime | None


class EvidenceFile(Model):
    """A file the approver looked at."""

    path: Text
    sha256: Sha256


class ForgeApproval(Model):
    """The matching approval on the forge (profile `enterprise`)."""

    provider: Literal["github"]
    pr: Annotated[int, Field(gt=0)]
    reviewer_login: Text
    verified: bool


class Approval(Model):
    """One decision of one person."""

    role: Role
    principal: Text
    at: DateTime
    decision: Literal["approve", "reject", "approve_with_conditions"]
    conditions: list[Condition] = []
    comment: Text | None = None
    evidence: Annotated[list[EvidenceFile], Field(min_length=1)]
    forge_approval: ForgeApproval | None = None

    @model_validator(mode="after")
    def _conditions_are_written_down(self) -> Self:
        if self.decision == "approve_with_conditions" and not self.conditions:
            raise ValueError("`approve_with_conditions` needs at least one condition")
        return self


# No `type` alias: its name would show up in the published schema of sign-offs.
RecordStatus = Literal[
    "pending", "approved", "approved_with_open_conditions", "rejected", "invalidated"
]


class Signoff(Model):
    """`migrations/<ID>/signoffs/<gate>.yaml`."""

    gate: Gate
    migration: MigrationId
    governance_profile: Profile
    break_glass: bool = False
    requested_at: DateTime
    review_bundle: Text | None = None
    approvals: list[Approval]
    status: RecordStatus


class RefdataChange(Model):
    """The versions of a reference table a change goes between: hashes of spec, CSV and contract."""

    from_: Sha256 | None = Field(alias="from")
    to: Sha256


class RefdataTotal(Model):
    """A total of a mart, as exact text. `before` is null when there was no mart."""

    column: Identifier
    before: Text | None
    after: Text | None


class RefdataMart(Model):
    """What the change does to one mart."""

    contract: ContractId
    rows_before: Annotated[int, Field(ge=0)] | None
    rows_after: Annotated[int, Field(ge=0)]
    rows_added: Annotated[int, Field(ge=0)]
    rows_removed: Annotated[int, Field(ge=0)]
    rows_changed: Annotated[int, Field(ge=0)]
    measures: list[RefdataTotal] = []


class RefdataImpact(Model):
    """What the approver saw move (SPEC 33.2)."""

    control_figures_moved: bool
    marts: list[RefdataMart]


class RefdataApproval(Model):
    """`reference_data/<domain>/<name>.approval.yaml`: the approval of one change."""

    refdata: ContractId
    governance_profile: Profile
    requested_at: DateTime
    change: RefdataChange
    impact: RefdataImpact
    approvals: list[Approval]
    status: RecordStatus
