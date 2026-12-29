"""Project configuration `harness.yaml` (SPEC 5.9)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Annotated, Literal

from pydantic import Field, JsonValue, field_validator

from harness.core.artifacts.base import (
    CREDENTIALS,
    Address,
    Gate,
    Identifier,
    Model,
    SecretName,
    Slug,
    Text,
    TimeZone,
)

type Names = Annotated[list[Identifier], Field(min_length=1)]


class ProjectInfo(Model):
    """The project."""

    name: Slug


class BusinessConfig(Model):
    """Business defaults of the project. Approved contracts keep their own values (D-047)."""

    timezone: TimeZone = "Asia/Ho_Chi_Minh"


class PackPin(Model):
    """A pack and the versions allowed."""

    name: Slug
    version: Text


class Platforms(Model):
    """Platforms in use."""

    reference_engine: Identifier
    enabled: Names
    live_credentials: list[Identifier] = []


class SecretsConfig(Model):
    """Which binding resolves every `*_secret_ref`."""

    binding: Identifier


class DatabaseConnection(Model):
    """A database. The address comes from a secret; `default_url` is for local demo data."""

    type: Literal["database"]
    url_secret_ref: SecretName
    default_url: Address | None = None
    read_only: Literal[True]
    dialect: Identifier


class FileConnection(Model):
    """A folder or a bucket."""

    type: Literal["file"]
    location: Address | None = None
    location_secret_ref: SecretName | None = None


class ApiConnection(Model):
    """An HTTP API."""

    type: Literal["api"]
    base_url: Address | None = None
    base_url_secret_ref: SecretName | None = None
    auth_secret_ref: SecretName | None = None


class StreamConnection(Model):
    """A message broker."""

    type: Literal["stream"]
    host_secret_ref: SecretName
    auth_secret_ref: SecretName | None = None


type Connection = Annotated[
    DatabaseConnection | FileConnection | ApiConnection | StreamConnection,
    Field(discriminator="type"),
]


class LegacyConfig(Model):
    """Legacy side of the demo."""

    emulation: bool


class LayerBindings(Model):
    """Bindings of a layer. The first one whose `supports()` passes wins."""

    default: Names
    by_platform: dict[Identifier, Names] = {}
    verify_with: list[Identifier] = []
    render: list[Identifier] = []
    export: list[Identifier] = []


class ApprovalBindings(LayerBindings):
    """Approvals also need to know the forge."""

    forge: Literal["github"] | None = None


class IngestionBindings(Model):
    """Ingestion is split by source type."""

    database: LayerBindings
    file: LayerBindings | None = None
    api: LayerBindings | None = None
    stream: LayerBindings | None = None
    saas: LayerBindings | None = None


class BindingsConfig(Model):
    """Layer names are those of SPEC 10."""

    connectors: LayerBindings
    ingestion: IngestionBindings
    transform: LayerBindings
    orchestration: LayerBindings
    semantic: LayerBindings
    monitoring: LayerBindings
    alerting: LayerBindings
    lineage: LayerBindings
    access_policy: LayerBindings
    approvals: ApprovalBindings
    break_store: LayerBindings
    delivery: LayerBindings
    report: LayerBindings
    infrastructure: LayerBindings
    catalog: LayerBindings


class Environment(Model):
    """One environment (29.1). Deploying is off unless it is turned on here."""

    platform: Identifier
    connections: list[Identifier] = []
    schema_prefix: Text
    deploy: bool = False
    promotion_gate: Gate | None


class Environments(Model):
    """The three environments."""

    dev: Environment
    uat: Environment
    prod: Environment


class EmailAlerting(Model):
    """Settings of the `email` alerting binding."""

    smtp_secret_ref: SecretName
    from_: Text = Field(alias="from")


class SlackAlerting(Model):
    """Settings of the `slack` alerting binding."""

    webhook_secret_ref: SecretName


class WebhookAlerting(Model):
    """Settings of the `webhook` alerting binding."""

    url_secret_ref: SecretName


class AlertingConfig(Model):
    """Settings per alerting binding."""

    email: EmailAlerting | None = None
    slack: SlackAlerting | None = None
    webhook: WebhookAlerting | None = None


class SandboxConfig(Model):
    """Name pattern of sandboxes."""

    pattern: Text


class AgentLimits(Model):
    """Budgets of one agent run."""

    max_rows: Annotated[int, Field(gt=0)]
    timeout_seconds: Annotated[int, Field(gt=0)]
    max_iterations: Annotated[int, Field(gt=0)]
    budget_minutes: Annotated[int, Field(gt=0)]


class RunnerTemplate(Model):
    """How to start one agent."""

    cmd: Text
    prompt_via: Literal["stdin", "argument", "file"]
    provider: Slug | None = None  # checked against `llm_providers_allowed` (26.3)


class AgentConfig(Model):
    """Headless runner (16.6)."""

    limits: AgentLimits
    runners: dict[Identifier, RunnerTemplate] = {}


class ShadowConfig(Model):
    """Number of shadow cycles before go-live."""

    cycles: Annotated[int, Field(ge=0)]


class EvidenceConfig(Model):
    """What evidence is committed."""

    commit_diffs: bool


class AuditConfig(Model):
    """Where the audit log is kept."""

    path: Text


SECRET_KEY = re.compile(r"(password|passwd|pwd|secret|token|credential|api_?key)$", re.IGNORECASE)


def _secret_keys(value: JsonValue, path: str = "") -> Iterator[str]:
    """Yield the keys that hold a secret instead of the name of one."""
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else key
            if SECRET_KEY.search(key) or (isinstance(item, str) and CREDENTIALS.search(item)):
                yield where
            yield from _secret_keys(item, where)
    elif isinstance(value, list):
        for item in value:
            yield from _secret_keys(item, path)


class ProjectConfig(Model):
    """`harness.yaml`."""

    project: ProjectInfo
    standards: Text
    packs: Annotated[list[PackPin], Field(min_length=1)]
    business: BusinessConfig = BusinessConfig()
    platforms: Platforms
    secrets: SecretsConfig
    connections: dict[Identifier, Connection]
    legacy: LegacyConfig
    bindings: BindingsConfig
    environments: Environments
    sandbox: SandboxConfig
    alerting: AlertingConfig = AlertingConfig()
    # Settings per catalog binding, such as a server address.
    catalog: dict[Identifier, dict[str, JsonValue]] = {}
    agent: AgentConfig | None = None
    shadow: ShadowConfig | None = None
    evidence: EvidenceConfig | None = None
    audit: AuditConfig | None = None

    @field_validator("catalog")
    @classmethod
    def _no_secrets(cls, value: dict[str, dict[str, JsonValue]]) -> dict[str, dict[str, JsonValue]]:
        found = [key for name, item in value.items() for key in _secret_keys(item, name)]
        if found:
            keys = ", ".join(f"`{key}`" for key in found)
            raise ValueError(f"{keys} must not hold a secret; use a `*_secret_ref` key")
        return value
