"""Data passed between the core and bindings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

# Bindings get plain data that the core has validated. The models live in `harness.core.artifacts`,
# which interfaces cannot import (NEU-003).
type Artifact = Mapping[str, Any]
type Profile = Mapping[str, Any]

type TargetStatus = Literal["full", "render_only", "stub"]
type Severity = Literal["error", "warning", "info"]


@dataclass(frozen=True, slots=True)
class BindingInfo:
    """What a binding declares about itself, without importing its tool.

    `target_status` is the status planned in SPEC 10. It says nothing about today's code:
    `implemented` does, and stays false while the module is empty. `factory` names the class as
    `module:Class`, so that a listing never imports the tool. `approach` says how a stub is meant
    to work. `landing_columns` are the columns that an ingestion binding adds for itself.
    """

    name: str
    layer: str
    target_status: TargetStatus
    implemented: bool = False
    extra: str | None = None
    modules: tuple[str, ...] = ()
    source_types: tuple[str, ...] = ()
    factory: str | None = None
    approach: str = ""
    landing_columns: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ExtractorContext:
    """What an extractor works with: the project, and a server when the source is live.

    `connector` is a `Connector`. `usage` is a file that replaces the default usage export.
    """

    root: Path
    source_name: str | None = None
    connector: Any = None
    usage: Path | None = None


@dataclass(frozen=True, slots=True)
class Finding:
    """One result of a check (SPEC 11)."""

    rule: str
    severity: Severity
    message: str
    hint: str = ""
    location: str = ""


@dataclass(frozen=True, slots=True)
class SupportReport:
    """Per-field capability check of one artifact on one platform."""

    supported: bool
    unsupported_fields: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RenderResult:
    """Files written by a renderer, relative to its output folder."""

    files: tuple[Path, ...]


@dataclass(frozen=True, slots=True)
class ExecContext:
    """Where an executor may write. Never outside the sandbox.

    `root` is the project folder. `secrets` holds what this run needs and nothing else, by the name
    of the secret. It stays out of every text form of this object (SEC-003). `select` names what to
    run of what was rendered, all of it when empty. `full_refresh` builds incremental relations
    again from nothing. `run_at` is the time of the run, in UTC without a zone: relations that keep
    history start and close versions at it.
    """

    env: str
    sandbox: str
    root: Path = Path()
    secrets: Mapping[str, str] = field(default_factory=dict, repr=False)
    select: tuple[str, ...] = ()
    full_refresh: bool = False
    run_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ExecResult:
    """Outcome of running rendered artifacts.

    `rows` counts the rows written, and `items` names what was loaded, such as files.
    """

    success: bool
    findings: tuple[Finding, ...] = ()
    rows: int = 0
    items: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DeployResult:
    """Outcome of a deployment."""

    success: bool
    findings: tuple[Finding, ...] = ()


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    """One column as reported by a connector."""

    name: str
    physical_type: str
    nullable: bool
    primary_key: bool = False


@dataclass(frozen=True, slots=True)
class QueryResult:
    """Rows read through a connector."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class PullRequest:
    """A pull request as a forge reports it. `author` is the forge login."""

    number: int
    author: str
    head_sha: str
    state: str
    url: str = ""
    merged: bool = False


@dataclass(frozen=True, slots=True)
class Review:
    """One review of a pull request. `state` uses the forge's words, such as `APPROVED`."""

    reviewer: str
    state: str
    submitted_at: str
    commit_id: str = ""


@dataclass(frozen=True, slots=True)
class ShownBlock:
    """A block as it stands in a rendered report.

    `cells` maps the place and the field of each shown value to the value. A place is a sorted tuple
    of `(field, key as text)`; the number of a table row is its key `#`, and a total leaves out what
    it adds up over. `text` is that of a text block. `labels` are the titles of the
    fields, as the reader sees them. `missing` is the reason why the tool cannot show the block; the
    report says so in its place, and there are no cells.
    """

    page: str
    name: str
    type: str
    cells: Mapping[tuple[tuple[tuple[str, str], ...], str], Any] = field(default_factory=dict)
    text: str = ""
    labels: Mapping[str, str] = field(default_factory=dict)
    missing: str = ""


@dataclass(frozen=True, slots=True)
class ShownData:
    """The rows of a dataset that a report shows next to its blocks, below their titles."""

    titles: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]


@dataclass(frozen=True, slots=True)
class ReportOutput:
    """A rendered report in one language, as a reader sees it.

    `datasets` are the rows that it shows by dataset; None when it shows blocks only.
    """

    language: str
    title: str
    parameters: Mapping[str, Any]
    pages: tuple[str, ...]
    blocks: tuple[ShownBlock, ...]
    datasets: Mapping[str, ShownData] | None = None
