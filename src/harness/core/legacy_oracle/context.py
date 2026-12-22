"""What one oracle run reads: the manifest, the bundle, the connection and the case."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from harness.core.artifacts.config import DatabaseConnection, ProjectConfig
from harness.core.artifacts.legacy import Bundle, ResultSet
from harness.core.artifacts.migration import Manifest, Oracle, ParityCase
from harness.core.config import load_config
from harness.core.connect import check_connection
from harness.core.legacy_oracle.sources import inside
from harness.core.loading import DocumentError, load_document
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.errors import ConfigError

MODES = ("live", "emulated", "snapshot", "workbook_snapshot")
DEFAULT_MAX_ROWS = 200_000


@dataclass(frozen=True)
class Context:
    """One migration, ready for its oracle."""

    project: Project
    folder: Path  # the migration folder
    manifest: Manifest
    bundle: Bundle
    config: ProjectConfig
    connection: DatabaseConnection
    label: str  # the migration id, for messages

    @property
    def oracle(self) -> Oracle | None:
        """The `legacy.oracle` block."""
        return self.manifest.legacy.oracle

    @property
    def result_set(self) -> ResultSet:
        """The result set that the migration compares (`legacy.dataset`)."""
        wanted = self.manifest.legacy.dataset
        for item in self.bundle.result_sets:
            if item.index == wanted or item.name == wanted:
                return item
        raise ConfigError(f"{self.label}: the bundle has no result set `{wanted}`.")

    @property
    def cases(self) -> list[ParityCase]:
        """The cases of `parity.cases`."""
        return list(self.manifest.parity.cases) if self.manifest.parity else []

    @property
    def max_rows(self) -> int:
        """At most this many rows are read (`parity.max_rows`)."""
        return self.manifest.parity.max_rows if self.manifest.parity else DEFAULT_MAX_ROWS

    @property
    def is_procedure(self) -> bool:
        """Tell whether the object takes parameters by a call."""
        return self.bundle.object.type == "procedure"

    @property
    def has_procedural_features(self) -> bool:
        """Tell whether the definition uses temp tables, loops, writes or the like."""
        features = self.bundle.procedural_features.model_dump()
        return any(bool(value) for value in features.values())

    def file(self, relative: str, field: str) -> Path:
        """Return a file of the migration folder named by a field."""
        return inside(self.folder, relative, field)

    def case(self, name: str | None) -> ParityCase:
        """Return a case of `parity.cases` by name."""
        known = [case.name for case in self.cases]
        if name is None:
            raise ConfigError(f"{self.label}: name a case (`--case`). Known: {_listed(known)}.")
        for case in self.cases:
            if case.name == name:
                return case
        raise ConfigError(
            f"{self.label} has no case `{name}` in `parity.cases`. Known: {_listed(known)}."
        )


def _listed(names: list[str]) -> str:
    return ", ".join(names) or "none"


def _model[T: BaseModel](model: type[T], data: Any, label: str) -> T:
    try:
        return model.model_validate_json(json.dumps(data, default=str), strict=True)
    except ValidationError as error:
        problems = "; ".join(
            f"`{'.'.join(map(str, item['loc']))}`: {item['msg']}"
            for item in error.errors(include_url=False)[:3]
        )
        raise ConfigError(f"{label} is not valid: {problems}. Run: harness lint") from error


def load_context(project: Project, migration: str, env: Mapping[str, str]) -> Context:
    """Read what the oracle of a migration needs, or explain what is missing."""
    artifact = find_migration(project, migration)
    manifest = _model(Manifest, artifact.data, artifact.path)
    folder = project.root / artifact.folder
    if not manifest.legacy.bundle:
        raise ConfigError(
            f"{manifest.id} has no `legacy.bundle`. Run: harness extract {manifest.id}"
        )
    path = inside(folder, manifest.legacy.bundle, "legacy.bundle")
    try:
        data = load_document(path).data
    except DocumentError as error:
        raise ConfigError(f"{path}: {error}") from error
    bundle = _model(Bundle, data, f"{artifact.folder}/{manifest.legacy.bundle}")
    config = load_config(project.root, env)
    connection = check_connection(config, manifest.legacy.system)
    return Context(project, folder, manifest, bundle, config, connection, manifest.id)
