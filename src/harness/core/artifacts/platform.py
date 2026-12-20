"""Platform profiles, type maps, the canonical function catalog (SPEC 7, 8) and resources (35)."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import Field, JsonValue, model_validator

from harness.core.artifacts.base import (
    BindingHints,
    Identifier,
    LogicalType,
    Model,
    QuestionId,
    Role,
    SecretName,
    Text,
    Version,
)

type Maturity = Literal["ga", "preview", "unknown"]


class Support(Model):
    """How well a platform supports something. Doubts name their open question."""

    maturity: Maturity = "ga"
    question: QuestionId | None = None
    note: Text | None = None

    @model_validator(mode="after")
    def _doubts_have_a_question(self) -> Self:
        if self.maturity != "ga" and self.question is None:
            raise ValueError(f"maturity `{self.maturity}` needs `question: Q-xxx` (SPEC 8)")
        return self


class IngestionSupport(Support):
    """How a platform ingests one source system type."""

    native: Identifier | None
    fallback: Identifier | None = None
    modes: list[Literal["full", "incremental", "cdc"]] = []
    deletes: list[Literal["soft", "hard"]] = []
    artifact: Identifier | None = None
    deploy: Identifier | None = None
    requires: list[Identifier] = []
    limits: dict[Identifier, int] = {}


class TransformSupport(Support):
    """How one transform binding works on a platform."""

    incremental_strategies: list[Literal["merge", "append", "insert_overwrite"]] = []


class PlatformBindings(Model):
    """Capabilities per layer, keyed by binding name (by source type for ingestion)."""

    ingestion: dict[Identifier, IngestionSupport] = {}
    transform: dict[Identifier, TransformSupport] = {}
    orchestration: dict[Identifier, Support] = {}
    semantic: dict[Identifier, Support] = {}


class PhysicalSupport(Support):
    """Which parts of a physical design (SPEC 31) a platform can carry out."""

    table_formats: list[Literal["native", "iceberg", "delta", "hudi"]] = ["native"]
    file_formats: list[Identifier] = []
    compressions: list[Identifier] = []
    partition_transforms: list[Literal["identity", "day", "month", "year", "bucket"]] = []
    max_partition_columns: Annotated[int, Field(gt=0)] | None = None
    cluster: bool = False
    max_cluster_columns: Annotated[int, Field(gt=0)] | None = None
    partition_with_cluster: bool = True
    sort: bool = False


class Naming(Model):
    """Identifier rules."""

    identifier_case: Literal["lower", "upper", "preserve"]
    max_identifier_length: Annotated[int, Field(gt=0)]
    levels: Annotated[list[Identifier], Field(min_length=1)]
    reserved_words: list[Text] = []


class ProfileSandbox(Model):
    """How a sandbox is isolated and removed."""

    isolation: Literal["schema", "database", "catalog"]
    pattern: Text
    cleanup: Text


class QuerySupport(Model):
    """How queries run."""

    connector: Identifier
    exposes_bytes_scanned: bool


class SecuritySupport(Model):
    """Mechanisms for row access and masking. Null when there is none."""

    row_access: Identifier | None
    masking: Identifier | None


class PlatformProfile(Model):
    """`platforms/<name>/profile.yaml`."""

    name: Identifier
    version: Version
    status: Literal["full", "render_only", "planned"]
    sql_dialect: Identifier
    naming: Naming
    sandbox: ProfileSandbox
    bindings: PlatformBindings
    query: QuerySupport
    security: SecuritySupport
    physical: PhysicalSupport | None = None
    binding_hints: BindingHints = {}


class TypeDefaults(Model):
    """Precision and scale when a contract gives none."""

    precision: Annotated[int, Field(gt=0)]
    scale: Annotated[int, Field(ge=0)]


class TypeRule(Model):
    """`render` is used for DDL, `accept` for conformance checks."""

    render: Text
    accept: Annotated[list[Text], Field(min_length=1)]
    default: TypeDefaults | None = None
    note: Text | None = None


class Typemap(Model):
    """`platforms/<name>/typemap.yaml`."""

    platform: Identifier
    version: Version
    types: dict[LogicalType, TypeRule]

    @model_validator(mode="after")
    def _all_types_mapped(self) -> Self:
        missing = sorted(set(LogicalType.__value__.__args__) - set(self.types))
        if missing:
            raise ValueError(f"no mapping for {', '.join(missing)} (SPEC Appendix B)")
        return self


class Vector(Model):
    """One test of a function."""

    in_: list[JsonValue] = Field(alias="in")
    out: JsonValue


class CanonicalFunction(Model):
    """A function that canonical SQL may use."""

    name: Identifier
    # How vectors are read: a call on literals, over a column, or over a column in order.
    kind: Literal["scalar", "aggregate", "window"] = "scalar"
    signature: Text
    semantics: Text
    nulls: Text
    vectors: Annotated[list[Vector], Field(min_length=1)]
    unsupported_on: list[Identifier] = []


class FunctionCatalog(Model):
    """`platforms/_canonical/functions.yaml`."""

    version: Version
    functions: Annotated[list[CanonicalFunction], Field(min_length=1)]


class FunctionOverrides(Model):
    """`platforms/<name>/functions.yaml`: translations the transpiler gets wrong."""

    platform: Identifier
    version: Version
    functions: dict[Identifier, Text]


class ZoneSchema(Model):
    """A schema, dataset or catalog of one zone."""

    zone: Literal["landing", "staging", "marts", "reference", "sandbox"]
    name: Identifier


class Compute(Model):
    """Compute in neutral sizes."""

    name: Identifier
    size: Literal["xs", "s", "m", "l", "xl"]
    auto_stop_minutes: Annotated[int, Field(gt=0)] | None = None
    max_concurrency: Annotated[int, Field(gt=0)] | None = None


class ResourceConnection(Model):
    """A connection the platform needs. Secrets by name only."""

    name: Identifier
    type: Identifier
    host_secret_ref: SecretName | None = None
    credential_secret_ref: SecretName | None = None


class ServiceIdentity(Model):
    """A technical account with governance roles."""

    name: Identifier
    roles: list[Role]


class Storage(Model):
    """A storage location."""

    name: Identifier
    kind: Literal["object_storage", "local"]
    location_secret_ref: SecretName | None = None


class ResourcesSpec(Model):
    """`infrastructure/<env>/<name>.resources.yaml`."""

    env: Identifier
    schemas: list[ZoneSchema] = []
    compute: list[Compute] = []
    connections: list[ResourceConnection] = []
    identities: list[ServiceIdentity] = []
    storage: list[Storage] = []
