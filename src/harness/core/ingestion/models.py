"""The job: one ingestion spec with its contracts, ready for any binding.

Every binding gets the same job and decides nothing on its own. That is what makes the results of
two bindings comparable (SPEC 5.5: bindings must not invent behavior).
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, JsonValue

from harness.core.artifacts.base import Model
from harness.core.artifacts.ingestion import SchemaEvolution
from harness.core.ingestion.types import ColumnKind


class Column(Model):
    """One landing column.

    `lost`: the table of the source has it no more, so new rows are null. `zoned`: the times of
    the source have an offset, or have none, or nobody said. `compared`: it tells whether a row that
    comes again has changed. `rounds`: a float that the spec rounds to the scale on purpose.
    """

    source: str
    name: str
    kind: ColumnKind
    type: str
    precision: int | None = None
    scale: int | None = None
    nullable: bool = True
    declared: str | None = None
    control_total: bool = False
    zoned: bool | None = None
    lost: bool = False
    compared: bool = True
    rounds: bool = False


class DatabaseInput(Model):
    """A table. The address is a secret, known here by name only."""

    type: Literal["database"] = "database"
    dialect: str
    address_ref: str
    default_address: str | None = None
    object_schema: str
    table: str


class FileInput(Model):
    """Files of one folder."""

    type: Literal["file"] = "file"
    location: str | None
    location_ref: str | None = None
    pattern: str
    format: str
    delimiter: str = ","
    encoding: str = "utf-8"
    header: bool = True
    key: tuple[str, ...] = ("name",)
    archive: bool = False


class ApiInput(Model):
    """An HTTP API."""

    type: Literal["api"] = "api"
    base_url: str | None
    base_url_ref: str | None = None
    endpoint: str
    method: str = "GET"
    paging: str | None = None
    paging_params: dict[str, JsonValue] = Field(default_factory=dict)
    auth_ref: str | None = None
    params: dict[str, JsonValue] = Field(default_factory=dict)
    record_path: str | None = None
    since_param: str | None = None
    requests: int | None = None
    per_seconds: int | None = None


class Target(Model):
    """The landing table."""

    platform: str
    database: str
    schema_name: str
    table: str

    @property
    def relation(self) -> str:
        """Return the quoted name of the table."""
        return f'"{self.schema_name}"."{self.table}"'


def _expect[T](source: object, kind: type[T]) -> T:
    if not isinstance(source, kind):
        raise TypeError(f"expected {kind.__name__}, got {type(source).__name__}")
    return source


class Job(Model):
    """What a binding needs to know, and nothing else."""

    spec: str
    env: str
    connection: str
    source_system: str
    source: DatabaseInput | FileInput | ApiInput
    target: Target
    columns: list[Column]
    mode: str
    strategy: str
    keys: tuple[str, ...] = ()
    cursor: str | None = None
    initial: JsonValue = None
    deletes: str = "none"
    soft_delete: str | None = None
    evolution: SchemaEvolution
    ignored: tuple[str, ...] = ()  # fields of the source that are left out on purpose

    @property
    def database(self) -> DatabaseInput:
        """Return the source of a database job."""
        return _expect(self.source, DatabaseInput)

    @property
    def files(self) -> FileInput:
        """Return the source of a file job."""
        return _expect(self.source, FileInput)

    @property
    def api(self) -> ApiInput:
        """Return the source of an API job."""
        return _expect(self.source, ApiInput)

    def column(self, name: str) -> Column:
        """Return a landing column by name."""
        return next(column for column in self.columns if column.name == name)

    def secret_names(self) -> list[str]:
        """Return the secrets that this job needs, by name."""
        found = {
            "database": ("address_ref",),
            "file": ("location_ref",),
            "api": ("base_url_ref", "auth_ref"),
        }[self.source.type]
        names = [getattr(self.source, key) for key in found]
        return [name for name in names if name]
