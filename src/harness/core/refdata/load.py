"""Turns a reference table into a job, so bindings load it and the harness checks it like any other.

A reference table has no SQL: its job carries the checked rows instead. Every binding writes it to
its own sandbox, next to what the transforms write, and replaces the whole table on each run.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from harness.core.artifacts.config import ProjectConfig
from harness.core.project import Project
from harness.core.refdata.data import RefTable, read_spec, read_table
from harness.core.transform.columns import database_of, output_columns
from harness.core.transform.lookup import contract_of, server_of
from harness.core.transform.models import OutputColumn, TransformJob
from harness.core.transform.schemas import Prefixes, default_binding, written_prefix
from harness.errors import CheckFailedError, ConfigError

SCHEMA = "ref"
SHOWN = 5


def checked_table(project: Project, name: str) -> RefTable:
    """Read a reference table that must be right (RDM-001)."""
    table = read_table(project, name)
    if table.problems:
        more = len(table.problems) - SHOWN
        raise CheckFailedError(
            f"{table.path} fails RDM-001: {'; '.join(table.problems[:SHOWN])}"
            f"{f'; and {more} more' if more > 0 else ''}."
        )
    return table


def refdata_relation(
    project: Project,
    config: ProjectConfig,
    name: str,
    env: str,
    binding: str,
    platform: str,
    prefix: Prefixes | None = None,
) -> tuple[str, str]:
    """Return the schema and the name a reference table is loaded to.

    The schema is the one of the contract's server on the platform, else `ref`.
    """
    contract = _contract(project, name)
    server = server_of(contract, platform) or {}
    tables = contract.get("schema") or [{}]
    table = str(tables[0].get("physicalName") or tables[0].get("name") or name.rpartition(".")[2])
    written = written_prefix(config, env, binding, platform, prefix)
    return f"{written}{server.get('schema') or SCHEMA}", table


def refdata_columns(project: Project, name: str, platform: str) -> tuple[OutputColumn, ...]:
    """Return the columns of a reference table. Its key holds no null, whatever is declared."""
    spec, _ = read_spec(project, name)
    dating = spec.effective_dating
    key = {*spec.key, *((dating.from_column,) if dating else ())}
    return tuple(
        column.model_copy(update={"nullable": column.nullable and column.name not in key})
        for column in output_columns(project, name, _contract(project, name), platform)
    )


def compile_refdata(
    project: Project,
    config: ProjectConfig,
    name: str,
    env: str = "dev",
    binding: str | None = None,
    platform: str | None = None,
    prefix: Prefixes | None = None,
) -> TransformJob:
    """Compile a reference table. Raise `CheckFailedError` when its data is wrong."""
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    platform = platform or str(environment.platform)
    binding = binding or default_binding(config, platform)
    table = checked_table(project, name)
    contract = _contract(project, name)
    schema, relation = refdata_relation(project, config, name, env, binding, platform, prefix)
    return TransformJob(
        id=name,
        layer="reference",
        pattern="reference",
        description=table.spec.description,
        env=env,
        binding=binding,
        platform=platform,
        database=database_of(server_of(contract, platform), platform),
        schema_name=schema,
        name=relation,
        contract=table.spec.contract,
        materialization="table",
        columns=refdata_columns(project, name, platform),
        grain=table.grain,
        keys=tuple(table.spec.key),
        sql="",
        query="",
        rows=tuple(table.rows),
        owner=table.spec.owner,
    )


def _contract(project: Project, name: str) -> Mapping[str, Any]:
    spec, _ = read_spec(project, name)
    return contract_of(project, spec.contract)
