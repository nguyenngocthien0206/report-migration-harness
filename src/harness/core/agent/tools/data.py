"""Data: schemas, masked queries, profiles and lineage. Nothing here writes, or shows a raw value.

What an agent may see is decided in `policy` and `classification`; `sources` puts a masked query in
the place of every table before anything runs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.agent.engine import plain, rows_allowed, run
from harness.core.agent.masking import KEY, is_keyed, masked_query
from harness.core.agent.sources import Legacy, Target
from harness.core.agent.tables import Prepared, Table, prepare
from harness.core.connect import DUCKDB, check_connection, open_database, source_address
from harness.core.legacy_oracle.dialects import transpile
from harness.core.oracle import find_migration
from harness.core.project import texts
from harness.core.reference import PLATFORM, open_target
from harness.core.sql.reading import TableName
from harness.core.transform.graph import build_order
from harness.core.transform.lookup import inputs_of
from harness.core.verify.scope import ingestion_files, transform_ids
from harness.errors import CheckFailedError, ConfigError, RefusedError
from harness.interfaces import ColumnInfo, QueryResult

MAX_CHARACTERS = 200_000  # of one answer, so that `max_rows` cannot be passed in one long text


@tool(data=True)
def discover_schema(call: Call, connection: str, table: str | None = None) -> dict[str, Any]:
    """List the tables of a legacy connection, or the columns of one table. Never any data.

    `contract` tells whether a contract describes the table. Only then its rows can be queried.
    """
    legacy, connector, dialect = _open_legacy(call, connection)
    try:
        if table is None:
            described = {name.lower() for name in legacy.tables()}
            names = [f"{legacy.schema}.{name}" for name in connector.list_relations(legacy.schema)]
            return {
                "tables": [{"table": name, "contract": name.lower() in described} for name in names]
            }
        schema, _, name = table.rpartition(".")
        columns: Sequence[ColumnInfo] = connector.describe(schema or legacy.schema, name)
        if not columns:
            raise ConfigError(f"Connection `{connection}` has no table `{table}`.")
        levels = {}
        try:
            found = legacy.table(TableName("", schema, name), dialect)
            levels = {item.name.lower(): item.level for item in found.columns}
        except RefusedError:
            pass  # no contract describes it: every classification is unknown
        return {
            "table": f"{schema or legacy.schema}.{name}",
            "columns": [
                {
                    "name": item.name,
                    "type": item.physical_type,
                    "nullable": item.nullable,
                    "classification": levels.get(item.name.lower()),
                }
                for item in columns
            ],
        }
    finally:
        connector.close()


@tool(data=True)
def query_legacy(
    call: Call, connection: str, sql: str, max_rows: int | None = None
) -> dict[str, Any]:
    """Run one SELECT on a legacy database, in its own SQL dialect, on tables such as `dbo.Orders`.

    Sensitive columns come back masked: equal values give equal texts, so joins and counts work.
    Filters and functions see the masked text too. Views and procedures: `harness oracle run`.
    """
    limit = rows_allowed(max_rows, call.limits)
    legacy, connector, dialect = _open_legacy(call, connection)
    try:
        if dialect != legacy.connection.dialect:  # the demo database is a DuckDB file
            sql = transpile(sql, legacy.connection.dialect, legacy.typed)
        prepared = prepare(sql, dialect, lambda name: legacy.table(name, dialect))
        return _answer(call, connector, prepared, dialect, limit)
    finally:
        connector.close()


@tool(data=True)
def query_target(
    call: Call, sql: str, migration: str | None = None, max_rows: int | None = None
) -> dict[str, Any]:
    """Run one SELECT on what the harness built, in the SQL of the reference engine (DuckDB).

    A table is a contract id in double quotes: `select * from "mart.retail.monthly_net_revenue"`.
    With `migration` it reads the sandbox of the last `verify`, else the `dev` environment.
    Sensitive columns come back masked, and so does what your SQL computes from them.
    """
    limit = rows_allowed(max_rows, call.limits)
    target = _target(call, migration)
    databases: set[str] = set()

    def find_table(name: TableName) -> Table:
        table, found = target.table(name)
        databases.add(found.database)
        return table

    prepared = prepare(sql, PLATFORM, find_table)
    if len(databases) != 1:
        raise ConfigError("A query reads at least one contract, and all of them in one database.")
    connector = open_target(call.root, databases.pop())
    try:
        return _answer(call, connector, prepared, PLATFORM, limit)
    finally:
        connector.close()


@tool(data=True)
def profile_table(
    call: Call, table: str, connection: str | None = None, migration: str | None = None
) -> dict[str, Any]:
    """Count rows, nulls and distinct values of every column, with min and max.

    `table` is a contract id, or a table of a legacy `connection`. Min and max of a masked column
    are not shown. A column without a known classification is left out.
    """
    if connection is not None:
        if migration is not None:
            raise ConfigError("Give a `connection` or a `migration`, not both.")
        legacy, connector, dialect = _open_legacy(call, connection)
        try:
            schema, _, name = table.rpartition(".")
            found = legacy.table(TableName("", schema, name), dialect)
            place, _, physical = found.name.rpartition(".")
            return _profile(call, connector, found, dialect, connector.describe(place, physical))
        finally:
            connector.close()
    found, relation = _target(call, migration).table(TableName("", "", table))
    connector = open_target(call.root, relation.database)
    try:
        described = connector.describe(relation.schema, relation.name)
        return _profile(call, connector, found, PLATFORM, described)
    finally:
        connector.close()


def _open_legacy(call: Call, name: str) -> tuple[Legacy, Any, str]:
    """Return the tables of a connection, the open connection and the SQL dialect it runs."""
    connection = check_connection(call.config, name)
    environment = getattr(call.config.environments, call.env, None)
    if environment is None or name not in environment.connections:
        raise RefusedError(f"The environment `{call.env}` has no connection `{name}`.")
    url = source_address(call.root, call.config, connection, call.environ)
    dialect = PLATFORM if url.startswith(DUCKDB) else connection.dialect
    connector = open_database(name, url, connection.dialect)
    base = call.base.project if call.base is not None else None
    legacy = Legacy(call.project, base, call.permissions, name, connection, connector.describe)
    return legacy, connector, dialect


def _target(call: Call, migration: str | None) -> Target:
    if migration is not None:
        find_migration(call.project, migration)
    return Target(call.project, call.base, call.permissions, call.config, call.env, migration)


def _run(
    call: Call, connector: Any, sql: str, dialect: str, *, keyed: bool, max_rows: int
) -> QueryResult:
    if keyed and dialect != PLATFORM:
        # SQLAlchemy reads `:name` as a parameter in texts too, so every other colon is escaped.
        sql = re.sub(rf":(?!{KEY}\b)", r"\\:", sql)
    params = {KEY: call.key} if keyed else None
    return run(connector, sql, params, max_rows=max_rows, limits=call.limits)


def _answer(
    call: Call, connector: Any, prepared: Prepared, dialect: str, limit: int
) -> dict[str, Any]:
    result = _run(call, connector, prepared.sql, dialect, keyed=prepared.keyed, max_rows=limit)
    rows: list[list[Any]] = []
    left = MAX_CHARACTERS
    for row in result.rows:
        shown = [plain(value) for value in row]
        left -= len(json.dumps(shown, ensure_ascii=False))
        if left < 0:
            break
        rows.append(shown)
    if result.rows and not rows:
        raise CheckFailedError("One row is too long to show. Do not put many rows into one text.")
    return {
        "columns": list(result.columns),
        "rows": rows,
        "row_count": len(rows),
        "truncated": result.truncated or len(rows) < len(result.rows),
        "masked": list(prepared.masked),
        "omitted": list(prepared.omitted),
    }


def _profile(
    call: Call, connector: Any, table: Table, dialect: str, described: Sequence[ColumnInfo]
) -> dict[str, Any]:
    kinds = {item.name.lower(): item.physical_type for item in described}
    shown = [item for item in table.columns if item.treatment != "refuse"]
    left, right = ("[", "]") if dialect == "tsql" else ('"', '"')
    parts = ["count(*)"]
    for item in shown:
        name = f"{left}{item.name.replace(right, right * 2)}{right}"
        ordered = item.treatment == "plain" and kinds.get(item.name.lower()) != "bit"
        ends = [f"min({name})", f"max({name})"] if ordered else ["null", "null"]
        parts += [f"count({name})", f"count(distinct {name})", *ends]
    listed = ", ".join(f"{part} as c{number}" for number, part in enumerate(parts))
    sql = f"select {listed} from ({masked_query(table.relation, table.columns, dialect)}) as t"  # noqa: S608
    row = _run(
        call, connector, sql, dialect, keyed=is_keyed(table.columns, dialect), max_rows=1
    ).rows[0]
    rows = int(row[0])
    columns = []
    for number, item in enumerate(shown):
        filled, distinct, low, high = row[1 + 4 * number : 5 + 4 * number]
        columns.append(
            {
                "name": item.name,
                "type": kinds.get(item.name.lower()),
                "classification": item.level,
                "masked": item.treatment != "plain",
                "nulls": rows - int(filled),
                "distinct": int(distinct),
                "min": plain(low),
                "max": plain(high),
            }
        )
    return {
        "table": table.name,
        "rows": rows,
        "columns": columns,
        "masked": table.masked,
        "omitted": table.refused,
    }


@tool()
def lineage(call: Call, migration: str) -> dict[str, Any]:
    """Return where the data of a migration comes from: source, landing, each transform, reports.

    `edges` go from what is read to what is written, with the spec that does it.
    """
    manifest = find_migration(call.project, migration)
    legacy = [
        read
        for item in call.project.of("bundle")
        if item.path.startswith(f"{manifest.folder}/")
        for read in texts(item.data, "lineage.reads.*")
    ]
    edges = []
    loads = {
        str((item.data.get("landing") or {}).get("contract")): item
        for item in call.project.of("ingest")
    }
    read: set[str] = set()
    transforms = call.project.by_id("transform")
    for name in build_order(call.project, transform_ids(call.project, manifest)):
        if name not in transforms:  # a reference table, which its steward keeps
            continue
        data = transforms[name].data
        output = str((data.get("output") or {}).get("contract") or name)
        for source in inputs_of(data).values():
            edges.append({"from": source, "to": output, "by": name})
            read.add(source)
    for target, item in sorted(loads.items()):
        if target in read or item.path in ingestion_files(call.project, manifest):
            source = str((item.data.get("source") or {}).get("contract"))
            edges.append({"from": source, "to": target, "by": str(item.data.get("id"))})
    reports = [
        {"report": str(item.data.get("id")), "path": item.path}
        for item in call.project.of("report")
        if item.path in texts(manifest.data, "reports.*")
    ]
    edges.sort(key=lambda edge: (edge["to"], edge["from"], edge["by"]))
    return {
        "migration": migration,
        "target": (manifest.data.get("target") or {}).get("contract"),
        "legacy_reads": sorted(set(legacy)),
        "edges": edges,
        "reports": reports,
    }
