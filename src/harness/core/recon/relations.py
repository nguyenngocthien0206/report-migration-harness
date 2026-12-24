"""Finds the relation behind a side of a reconciliation, in `dev` or in a sandbox."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.ingestion.job import compile_job
from harness.core.project import Project
from harness.core.transform.columns import database_of
from harness.core.transform.job import compile_relation
from harness.core.transform.lookup import builder_of, contract_of, server_of
from harness.core.transform.schemas import Prefixes, default_binding
from harness.core.verify.sandbox import PLATFORM, open_target
from harness.errors import ConfigError

QUARANTINE = "__quarantine"
REASON = "reason_code"


class MissingRelationError(ConfigError):
    """The data of a side was not loaded or built yet."""


@dataclass(frozen=True, slots=True)
class Schemas:
    """Where the data is: an environment, or the sandbox of a migration.

    `landing` and `outputs` replace the schema prefixes, as in `harness verify`.
    """

    env: str = "dev"
    landing: str | None = None
    outputs: Prefixes | None = None
    binding: str | None = None


@dataclass(frozen=True, slots=True)
class Relation:
    """A table or view of the reference engine, with the contract it follows."""

    database: str
    schema: str
    name: str
    contract: Mapping[str, Any]


def relation_of(
    project: Project, config: ProjectConfig, contract_id: str, schemas: Schemas
) -> Relation:
    """Return the relation of a contract, or explain which command makes it."""
    contract = contract_of(project, contract_id)
    environment = getattr(config.environments, schemas.env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{schemas.env}`.")
    if str(environment.platform) != PLATFORM:
        raise ConfigError(f"Reconciliation runs on `{PLATFORM}`, the reference engine, only.")
    for name, artifact in sorted(project.by_id("ingest").items()):
        if (artifact.data.get("landing") or {}).get("contract") == contract_id:
            target = compile_job(project, config, name, schemas.env, prefix=schemas.landing).target
            found = Relation(target.database, target.schema_name, target.table, contract)
            return _existing(project, found, contract_id, f"harness ingest run {name}")
    server = server_of(contract, PLATFORM)
    builder = builder_of(project, contract_id)
    if builder is not None:
        binding = schemas.binding or default_binding(config, PLATFORM)
        schema, table = compile_relation(
            project, config, builder, schemas.env, binding, PLATFORM, schemas.outputs
        )
        found = Relation(database_of(server, PLATFORM), schema, table, contract)
        return _existing(project, found, contract_id, f"harness transform build {builder}")
    if server is None or not server.get("schema"):
        raise ConfigError(f"Nothing loads or builds `{contract_id}`, so it cannot be compared.")
    prefix = schemas.outputs.tables if schemas.outputs else environment.schema_prefix
    tables = contract.get("schema") or [{}]
    table = str(tables[0].get("physicalName") or tables[0].get("name") or contract_id)
    found = Relation(database_of(server, PLATFORM), f"{prefix}{server['schema']}", table, contract)
    return _existing(project, found, contract_id, "the job that loads it")


def _existing(project: Project, found: Relation, contract: str, command: str) -> Relation:
    if not exists(project, found):
        raise MissingRelationError(
            f"`{contract}` has no data yet ({found.schema}.{found.name}). Run: {command}"
        )
    return found


def exists(project: Project, relation: Relation) -> bool:
    """Tell whether a relation is there."""
    if not (project.root / relation.database).is_file():
        return False
    engine = open_target(project.root, relation.database)
    try:
        return bool(engine.describe(relation.schema, relation.name))
    finally:
        engine.close()


def quarantine_of(project: Project, relation: Relation) -> Relation | None:
    """Return the table with the rows that staging refused, when there is one."""
    found = Relation(
        relation.database, relation.schema, f"{relation.name}{QUARANTINE}", relation.contract
    )
    return found if exists(project, found) else None
