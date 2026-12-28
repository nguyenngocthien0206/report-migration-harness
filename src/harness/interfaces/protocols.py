"""Protocols implemented by bindings (SPEC 6.2, 10)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from harness.interfaces.types import (
    Artifact,
    ColumnInfo,
    DeployResult,
    ExecContext,
    ExecResult,
    Finding,
    Profile,
    PullRequest,
    QueryResult,
    RenderResult,
    ReportOutput,
    Review,
    SupportReport,
)


@runtime_checkable
class Component(Protocol):
    """Identity shared by everything that plugs into a layer."""

    name: str
    layer: str
    version: str


@runtime_checkable
class Binding(Component, Protocol):
    """Common contract of every binding that renders artifacts."""

    def supports(self, artifact: Artifact, profile: Profile) -> SupportReport:
        """Check every field of the artifact against the platform."""
        ...

    def render(self, artifact: Artifact, profile: Profile, out: Path) -> RenderResult:
        """Write tool artifacts. Pure and deterministic."""
        ...

    def validate(self, out: Path) -> list[Finding]:
        """Run offline structural checks on rendered artifacts."""
        ...


@runtime_checkable
class ExecutableBinding(Binding, Protocol):
    """A binding that can also run what it rendered, in a sandbox only."""

    def execute(self, out: Path, ctx: ExecContext) -> ExecResult:
        """Run rendered artifacts inside the sandbox."""
        ...


@runtime_checkable
class DeployableBinding(Binding, Protocol):
    """A binding that can deploy, behind the deploy flag."""

    def deploy(self, out: Path, env: str) -> DeployResult:
        """Deploy rendered artifacts to an environment."""
        ...


class IngestionBinding(Binding, Protocol):
    """Moves one source object to one landing table."""


class TransformBinding(Binding, Protocol):
    """Builds relations from transform specs and canonical SQL."""


class OrchestrationBinding(Binding, Protocol):
    """Turns pipeline specs into scheduler artifacts."""


@runtime_checkable
class SemanticBinding(Binding, Protocol):
    """Exposes pack metrics through a semantic tool."""

    def query(self, out: Path, ctx: ExecContext, metric: str) -> QueryResult:
        """Read one rendered metric by period from the database at `ctx.sandbox`, in a sandbox."""
        ...


# The next layers act at run time. Their own problems add the methods they need.
class MonitoringBinding(Binding, Protocol):
    """Runs monitors and data quality checks."""


class AlertingBinding(Binding, Protocol):
    """Delivers alerts to a channel."""


class LineageBinding(Binding, Protocol):
    """Emits lineage events."""


class AccessPolicyBinding(Binding, Protocol):
    """Turns access policies into grants, row filters and masks."""


class ApprovalsBinding(Component, Protocol):
    """Reads the reviews that back sign-off approvals on a forge (SPEC 26.2).

    It opens no pull request: the harness never pushes, so a human opens it (Q-049).
    """

    def pull_request(self, number: int) -> PullRequest:
        """Return a pull request, or raise when the forge does not know it."""
        ...

    def reviews(self, number: int) -> Sequence[Review]:
        """Return every review of a pull request, oldest first."""
        ...

    def files(self, number: int) -> Sequence[str]:
        """Return the paths a pull request changes."""
        ...

    def team_members(self, team: str) -> Sequence[str]:
        """Return the logins of a team named `org/team`."""
        ...


class BreakStoreBinding(Component, Protocol):
    """Stores reconciliation breaks. A record is only ever added, never changed (SPEC 25.4)."""

    def environments(self) -> Sequence[str]:
        """Return the environments that have records, sorted."""
        ...

    def read(self, env: str) -> Sequence[Mapping[str, Any]]:
        """Return every record of an environment, oldest first."""
        ...

    def append(self, env: str, records: Sequence[Mapping[str, Any]]) -> None:
        """Add records. The last record of a break is its current state."""
        ...


class DeliveryBinding(Binding, Protocol):
    """Sends report outputs to their audience."""


class InfrastructureBinding(Binding, Protocol):
    """Turns resource specs into platform resources."""


@runtime_checkable
class ReportBinding(Binding, Protocol):
    """Turns report specs into reports. The artifact holds the job, and its results by language."""

    def read(
        self, out: Path, ctx: ExecContext, parameters: Mapping[str, Any]
    ) -> Sequence[ReportOutput]:
        """Read back what a reader sees in the rendered report, one output per language.

        A report that queries its data itself reads the database at `ctx.sandbox`, with the given
        value of each parameter.
        """
        ...


class SecretsBinding(Component, Protocol):
    """Resolves secrets referenced by name."""

    def resolve(self, secret_ref: str) -> str:
        """Return the secret, or raise a ConfigError when it is missing."""
        ...


class Connector(Component, Protocol):
    """The only way the core talks to a database."""

    dialect: str
    read_only: bool

    def query(
        self,
        sql: str,
        params: Mapping[str, Any] | None = None,
        *,
        max_rows: int,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        """Run a query and return at most `max_rows` rows, within a time limit."""
        ...

    def stream(
        self, sql: str, params: Mapping[str, Any] | None = None, *, batch_size: int = 10_000
    ) -> Iterator[list[tuple[Any, ...]]]:
        """Run a query and yield all its rows in batches."""
        ...

    def execute(self, sql: str) -> None:
        """Run a statement. Refused when the connector is read-only."""
        ...

    def list_relations(self, schema: str) -> Sequence[str]:
        """List tables and views of a schema, sorted by name."""
        ...

    def describe(self, schema: str, relation: str) -> Sequence[ColumnInfo]:
        """Describe the columns of one relation, in ordinal order."""
        ...

    def close(self) -> None:
        """Release the connection."""
        ...


class WritableConnector(Connector, Protocol):
    """A connector that can also write, for the target platform."""

    def transaction(self) -> AbstractContextManager[None]:
        """Keep everything that the body does, or nothing when it raises."""
        ...

    def insert(self, relation: str, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
        """Insert rows into a relation and return their number."""
        ...


class ParquetReader(Protocol):
    """Reads Parquet files. The reference engine does it, so that the core needs no library."""

    @staticmethod
    def read_parquet(path: Path) -> tuple[Sequence[ColumnInfo], Iterator[dict[str, Any]]]:
        """Return the columns of a file and its records."""
        ...


class CatalogClient(Component, Protocol):
    """Publishes contracts, products and lineage. Git stays the source of truth."""

    def push(self, artifacts: Sequence[Artifact]) -> list[Finding]:
        """Publish artifacts and report what could not be published."""
        ...

    def get(self, artifact_id: str) -> Artifact | None:
        """Read one artifact back, or None when it is unknown."""
        ...


class Extractor(Protocol):
    """Reads a legacy object into a bundle. Deterministic and LLM-free."""

    def can_handle(self, ref: str) -> bool:
        """Tell whether this extractor understands the reference."""
        ...

    def extract(self, ref: str, out_dir: Path) -> Artifact:
        """Write the bundle under `out_dir` and return it."""
        ...

    def review(self, ref: str) -> Sequence[str]:
        """Return why a person has to look at the bundle."""
        ...
