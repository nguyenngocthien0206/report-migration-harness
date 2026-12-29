"""Finds the table behind a name in a query: its relation, its contracts and how it is shown."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any

from harness.core.agent.classification import columns_of
from harness.core.agent.policy import Permissions
from harness.core.agent.tables import Table
from harness.core.artifacts.config import DatabaseConnection, ProjectConfig
from harness.core.base import Base
from harness.core.discovery import DATABASES
from harness.core.exposure import Exposure
from harness.core.project import Project, find
from harness.core.recon.relations import Relation, Schemas, relation_of
from harness.core.reference import PLATFORM, open_target, relation
from harness.core.sql.reading import TableName
from harness.core.transform.builds import digest_of, recorded
from harness.core.transform.graph import build_order
from harness.core.transform.job import compile_relation
from harness.core.transform.lookup import builder_of
from harness.core.transform.schemas import Prefixes, default_binding
from harness.core.verify.scope import sandbox_prefix
from harness.errors import RefusedError
from harness.interfaces import ColumnInfo

LEGACY = ("sys.", "legacy.")


@dataclass(frozen=True, slots=True)
class Legacy:
    """The tables of one legacy connection."""

    working: Project
    base: Project | None
    permissions: Permissions
    name: str
    connection: DatabaseConnection
    describe: Callable[[str, str], Sequence[ColumnInfo]]

    @property
    def schema(self) -> str:
        """Return the schema of a table that is named without one."""
        return DATABASES.get(self.connection.dialect, ("",))[0]

    def tables(self) -> list[str]:
        """Return the tables that a contract describes, as `schema.name`."""
        found: dict[str, str] = {}
        for contract in _legacy_contracts(self.working, self.name):
            for text in _physical(contract, self.schema):
                found.setdefault(text.lower(), text)
        return [found[key] for key in sorted(found)]

    def table(self, asked: TableName, dialect: str) -> Table:
        """Return one table, or refuse it."""
        schema = asked.schema or self.schema
        wanted = f"{schema}.{asked.name}".lower()
        physical = next((name for name in self.tables() if name.lower() == wanted), None)
        if asked.catalog or physical is None:
            raise RefusedError(
                f"No contract describes `{asked}` of connection `{self.name}`, so it is not "
                f"shown. Described: {', '.join(self.tables()) or 'none'}. A view or a procedure "
                "is run by `harness oracle run`."
            )

        def contracts(project: Project) -> Iterator[Mapping[str, Any]]:
            for contract in _legacy_contracts(project, self.name):
                # One table at a time: another one may have a column of the same name.
                for item in contract.get("schema") or []:
                    alone = {**contract, "schema": [item]}
                    if wanted in (text.lower() for text in _physical(alone, self.schema)):
                        yield alone

        found_schema, _, name = physical.rpartition(".")
        described = self.describe(found_schema, name)
        shown = columns_of(
            self.working, self.base, self.permissions, contracts, described, physical=True
        )
        quoted = f"[{found_schema}].[{name}]" if dialect == "tsql" else relation(found_schema, name)
        return Table(physical, shown, quoted)

    def typed(self, schema: str, name: str) -> list[tuple[str, str, bool]]:
        """Return name, type and nullable of the columns, as the masked table has them."""
        try:
            table = self.table(TableName("", schema, name), "duckdb")
        except RefusedError:
            return []  # refused with its reason when the query is prepared
        masked = {*table.masked}
        return [
            (item.name, "varchar" if item.name in masked else item.physical_type, item.nullable)
            for item in self.describe(schema or self.schema, name)
        ]


def _legacy_contracts(project: Project, connection: str) -> Iterator[Mapping[str, Any]]:
    """Yield the contracts of the tables behind a connection of `harness.yaml`."""
    loaded = {
        str((item.data.get("source") or {}).get("contract"))
        for item in project.of("ingest")
        if (item.data.get("source") or {}).get("connection") == connection
    }
    labels = {connection.lower(), f"{connection}-legacy".lower()}
    for artifact in project.of("contract"):
        contract = artifact.data
        name = str(contract.get("id"))
        if not name.startswith(LEGACY):
            continue
        servers = [
            str(server.get(key)).lower()
            for _, server in find(contract, "servers.*")
            if isinstance(server, dict)
            for key in ("server", "database")
        ]
        if name in loaded or labels.intersection(servers):
            yield contract


def _physical(contract: Mapping[str, Any], default: str) -> Iterator[str]:
    """Yield the tables of a contract as `schema.name`."""
    for _, item in find(contract, "schema.*"):
        if isinstance(item, dict) and item.get("physicalType") != "query":
            text = str(item.get("physicalName") or item.get("name") or "")
            if text:
                yield text if "." in text else f"{default}.{text}"


@dataclass(frozen=True, slots=True)
class Target:
    """The relations of the target platform, in `dev` or in the sandbox of a migration."""

    working: Project
    base: Base | None
    permissions: Permissions
    config: ProjectConfig
    env: str
    migration: str | None

    def table(self, asked: TableName) -> tuple[Table, Relation]:
        """Return the relation of a contract, or refuse the name."""
        name = asked.name
        plain = not asked.schema and not asked.catalog
        if not plain or name not in self.working.ids("contract") or name.startswith(LEGACY):
            raise RefusedError(
                f"`{name}` is no contract of the target platform. Name one in quotes, such as "
                f'"{_example(self.working)}".'
            )

        def contracts(project: Project) -> Iterator[Mapping[str, Any]]:
            for artifact in project.named("contract", name):
                yield artifact.data

        exposure = Exposure(self.working, self.base)
        found = relation_of(self.working, self.config, name, self._schemas())
        self._check_built(exposure, name, found)
        engine = open_target(self.working.root, found.database)
        try:
            described = engine.describe(found.schema, found.name)
        finally:
            engine.close()
        shown = columns_of(
            self.working,
            self.base.project if self.base is not None else None,
            self.permissions,
            contracts,
            described,
            physical=False,
            carried=partial(exposure.of, name),
        )
        return Table(name, shown, relation(found.schema, found.name)), found

    def _check_built(self, exposure: Exposure, contract: str, found: Relation) -> None:
        """Refuse a table that was filled by other SQL than the project has now.

        What a column may show follows from the SQL, so the two must belong together.
        """
        builder = builder_of(self.working, contract)
        if builder is None:
            before = self.base.project if self.base is not None else None
            left = before is not None and builder_of(before, contract) is not None
            if left or recorded(self.working, found.schema, found.name) is not None:
                raise RefusedError(
                    f"The table of `{contract}` was built by a transform that no longer writes "
                    "this contract, so nobody can tell what the table shows. Put it back."
                )
            return
        schemas = self._schemas()
        binding = schemas.binding or default_binding(self.config, PLATFORM)
        for name in build_order(self.working, [builder]):
            place = compile_relation(
                self.working, self.config, name, self.env, binding, PLATFORM, schemas.outputs
            )
            used = recorded(self.working, *place)
            now = (digest_of(self.working, name),)
            if used != now and (used is not None or exposure.changed(name)):
                command = (
                    f"harness verify {self.migration}"
                    if self.migration is not None
                    else f"harness transform build {name} --full-refresh"
                )
                raise RefusedError(
                    f"`{name}` changed since its table was built, so nobody can tell what the "
                    f"table shows. Run: {command}"
                )

    def _schemas(self) -> Schemas:
        if self.migration is None:
            return Schemas(self.env)
        prefix = sandbox_prefix(self.config, self.migration)
        binding = default_binding(self.config, PLATFORM)
        return Schemas(self.env, prefix, Prefixes(f"{prefix}{binding}_", prefix), binding)


def _example(project: Project) -> str:
    names = sorted(name for name in project.ids("contract") if not name.startswith(LEGACY))
    return next((name for name in names if name.startswith("mart.")), names[0] if names else "...")
