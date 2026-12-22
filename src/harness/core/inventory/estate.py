"""The legacy objects of one server with their usage, as an extractor read them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal, Protocol

from harness.core.sql.tsql import Definition, SchemaCatalog

PERIOD = 180  # days without a run before an object counts as unused
OVERLAP = 0.8  # share of common columns above which two column sets are one


@dataclass(frozen=True, slots=True)
class Usage:
    """Runs in the last 180 days. Null means that nobody knows, which is not zero."""

    executions: int | None
    last_on: str | None = None
    last_by: str | None = None


@dataclass(frozen=True, slots=True)
class Job:
    """One step of a scheduled job."""

    name: str
    step: str
    database: str
    command: str
    schedule: str | None
    enabled: bool


@dataclass(frozen=True)
class Estate:
    """Definitions and usage. The keys of the mappings are full names in lower case."""

    kind: Literal["sqlserver"]
    mode: Literal["files", "live"]
    connection: str | None
    definitions: tuple[Definition, ...]
    usage: Mapping[str, Usage] = field(default_factory=dict)
    jobs: tuple[Job, ...] = ()
    dates: Mapping[str, tuple[str, str]] = field(default_factory=dict)  # created, modified
    warnings: tuple[str, ...] = ()

    @cached_property
    def catalog(self) -> SchemaCatalog:
        """Return the parsed definitions."""
        return SchemaCatalog(self.definitions)

    @cached_property
    def jobs_of(self) -> dict[str, list[Job]]:
        """Return the job steps that name each object."""
        found: dict[str, list[Job]] = {}
        for job in self.jobs:
            for name in self.catalog.mentioned(job.command, job.database):
                found.setdefault(name, []).append(job)
        return found

    def usage_of(self, name: str) -> Usage:
        """Return the usage of an object."""
        return self.usage.get(name.lower(), Usage(None))


class Scanner(Protocol):
    """An extractor that can read a whole server."""

    def scan(self) -> Estate:
        """Read every definition, the usage and the jobs."""
        ...
