"""Ingestion spec (SPEC 5.5) with its source types (SPEC 30)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from pydantic import Discriminator, Field, JsonValue, Tag, model_validator

from harness.core.artifacts.base import (
    BindingHints,
    ContractId,
    Cron,
    Identifier,
    IngestId,
    Latency,
    Model,
    Schedule,
    SecretName,
    Text,
)


class DatabaseObject(Model):
    """A table or view of the source database."""

    schema_name: Text = Field(alias="schema")
    table: Text


class DatabaseSource(Model):
    """A relational source. This is the default type."""

    type: Literal["database"] = "database"
    connection: Identifier
    contract: ContractId
    object: DatabaseObject


class Arrival(Model):
    """When files are expected."""

    expected_cron: Cron
    late_after: Text


class FileSource(Model):
    """Files in a folder, on SFTP or in object storage."""

    type: Literal["file"]
    connection: Identifier
    contract: ContractId
    location: Text | None = None
    pattern: Text
    format: Literal["csv", "xlsx", "parquet", "json", "jsonl"]
    options: dict[str, JsonValue] = {}
    arrival: Arrival | None = None
    file_key: list[Text] = []
    archive_after_load: bool = False


class Pagination(Model):
    """How the API splits its answer into pages."""

    type: Literal["page", "cursor", "offset", "link"]
    params: dict[str, JsonValue] = {}


class ApiIncremental(Model):
    """How to ask the API for new records only."""

    param: Text
    cursor_field: Text


class RateLimit(Model):
    """How fast the API may be called."""

    requests: Annotated[int, Field(gt=0)]
    per_seconds: Annotated[int, Field(gt=0)]


class ApiSource(Model):
    """An HTTP API."""

    type: Literal["api"]
    connection: Identifier
    contract: ContractId
    endpoint: Text
    method: Literal["GET", "POST"] = "GET"
    pagination: Pagination | None = None
    auth_ref: SecretName | None = None
    params: dict[str, JsonValue] = {}
    record_path: Text | None = None
    incremental: ApiIncremental | None = None
    rate_limit: RateLimit | None = None


class StreamSource(Model):
    """A topic. Bindings are stubs in this phase."""

    type: Literal["stream"]
    connection: Identifier
    contract: ContractId
    topic: Text
    format: Literal["json", "avro", "protobuf"]
    schema_ref: Text | None = None
    start: Literal["earliest", "latest"]
    delivery: Literal["at_least_once", "exactly_once"]
    landing_mode: Literal["append", "upsert"]


class SaasSource(Model):
    """A packaged application."""

    type: Literal["saas"]
    connection: Identifier
    contract: ContractId
    connector: Identifier
    objects: Annotated[list[Text], Field(min_length=1)]
    incremental: bool = False


def _source_type(value: Any) -> Any:
    """Return the source type; `database` when the spec does not say."""
    if isinstance(value, dict):
        return value.get("type", "database")
    return getattr(value, "type", None)


type Source = Annotated[
    Annotated[DatabaseSource, Tag("database")]
    | Annotated[FileSource, Tag("file")]
    | Annotated[ApiSource, Tag("api")]
    | Annotated[StreamSource, Tag("stream")]
    | Annotated[SaasSource, Tag("saas")],
    Discriminator(_source_type),
]


class LandingNaming(Model):
    """Names on the target platform."""

    schema_name: Identifier = Field(alias="schema")
    table: Identifier
    column_case: Literal["snake", "keep"] = "snake"


class Landing(Model):
    """Where the data lands."""

    contract: ContractId
    naming: LandingNaming


class Cursor(Model):
    """The column that tells which rows are new."""

    column: Text
    initial_value: JsonValue = None


class LoadColumns(Model):
    """Which source columns are loaded."""

    include: Literal["all"] | list[Text] = "all"
    exclude: list[Text] = []


class Load(Model):
    """How rows are moved."""

    mode: Literal["full", "incremental", "cdc"]
    strategy: Literal["append", "replace", "merge", "scd2"]
    primary_key: list[Text] = []
    cursor: Cursor | None = None
    deletes: Literal["none", "soft", "hard"] = "none"
    soft_delete_column: Text | None = None
    columns: LoadColumns = LoadColumns()
    type_overrides: dict[str, Text] = {}

    @model_validator(mode="after")
    def _soft_deletes_name_their_column(self) -> Self:
        if self.deletes == "soft" and not self.soft_delete_column:
            raise ValueError("`deletes: soft` needs `soft_delete_column`")
        return self


type SchemaChange = Literal["allow", "ignore", "fail"]


class SchemaEvolution(Model):
    """What happens when the source structure changes."""

    add_columns: SchemaChange
    type_change: SchemaChange
    drop_columns: SchemaChange


class IngestSla(Model):
    """Service level of the landing table."""

    latency: Latency


class IngestionSpec(Model):
    """`ingestion/<system>/<name>.ingest.yaml`."""

    id: IngestId
    system: Identifier
    description: Text
    source: Source
    landing: Landing
    load: Load
    schedule: Schedule | None = None
    schema_evolution: SchemaEvolution
    quality_on_land: list[Literal["row_count_vs_source", "pk_unique", "not_null_pk"]] = []
    sla: IngestSla | None = None
    owner: Text
    binding_hints: BindingHints = {}
