"""The live source: catalog views, usage and jobs of SQL Server 2017 and 2019 (SPEC 6.1).

Only `SELECT` runs here. A missing permission leaves a gap and a warning, never an error. The
columns, permissions and limits of every view are in docs/REFERENCES.md.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

from harness.core.inventory.estate import PERIOD, Estate, Job, Usage
from harness.core.sql.tsql import NO_NAME, Definition, ResultColumn, SchemaCatalog
from harness.errors import HarnessError, InfrastructureError
from harness.extractors.sqlserver_object.files import definition, not_read, read_usage
from harness.interfaces import Connector, ExtractorContext

MAX_ROWS = 100_000

DATABASES = """
select name, has_dbaccess(name) as allowed from sys.databases
where database_id > 4 and state = 0 order by name"""
MODULES = """
select s.name as schema_name, o.name as name, rtrim(o.type) as type, o.create_date, o.modify_date,
  m.definition
from {db}.sys.objects o
join {db}.sys.schemas s on s.schema_id = o.schema_id
left join {db}.sys.sql_modules m on m.object_id = o.object_id
where o.type in ('V', 'P', 'FN', 'IF', 'TF', 'FS', 'FT', 'PC') and o.is_ms_shipped = 0
order by s.name, o.name"""
OTHERS = """
select s.name as schema_name, o.name as name, rtrim(o.type) as type
from {db}.sys.objects o
join {db}.sys.schemas s on s.schema_id = o.schema_id
where o.type in ('TR', 'SN') and o.is_ms_shipped = 0
order by s.name, o.name"""
# An alias type joins the type it is made of. A CLR type has none, so it keeps its name.
COLUMNS = """
select s.name as schema_name, o.name as table_name, c.name as column_name,
  coalesce(b.name, t.name) as type_name, c.max_length, c.precision, c.scale,
  c.is_nullable
from {db}.sys.columns c
join {db}.sys.objects o on o.object_id = c.object_id and o.type = 'U' and o.is_ms_shipped = 0
join {db}.sys.schemas s on s.schema_id = o.schema_id
join {db}.sys.types t on t.user_type_id = c.user_type_id
left join {db}.sys.types b on b.user_type_id = t.system_type_id
order by s.name, o.name, c.column_id"""
MAY_READ = "select has_perms_by_name({name}, 'DATABASE', 'VIEW DEFINITION') as allowed"
STARTED = "select sqlserver_start_time from sys.dm_os_sys_info"
CACHED = """
select db_name(x.database_id) as database_name,
  object_schema_name(x.object_id, x.database_id) as schema_name,
  object_name(x.object_id, x.database_id) as name,
  sum(x.execution_count) as runs, max(x.last_execution_time) as last_run
from (
  select database_id, object_id, execution_count, last_execution_time
  from sys.dm_exec_procedure_stats
  union all
  select database_id, object_id, execution_count, last_execution_time
  from sys.dm_exec_function_stats
) x
where x.database_id > 4 and x.database_id < 32767
  and x.last_execution_time >= dateadd(day, -{days}, getdate())
group by x.database_id, x.object_id"""
CACHED_TEXTS = """
select db_name(convert(int, a.value)) as database_name, t.text, q.runs, q.last_run
from (
  select sql_handle, max(plan_handle) as plan_handle, max(execution_count) as runs,
    max(last_execution_time) as last_run
  from sys.dm_exec_query_stats group by sql_handle
) q
cross apply sys.dm_exec_sql_text(q.sql_handle) t
cross apply (
  select value from sys.dm_exec_plan_attributes(q.plan_handle) where attribute = 'dbid'
) a
where t.objectid is null and convert(int, a.value) > 4
  and q.last_run >= dateadd(day, -{days}, getdate())"""
STORED = """
select object_schema_name(q.object_id, db_id({name})) as schema_name,
  object_name(q.object_id, db_id({name})) as name,
  case when q.object_id = 0 then t.query_sql_text end as text, r.runs, r.last_run
from (
  select p.query_id, sum(s.count_executions) as runs, max(s.last_execution_time) as last_run
  from {db}.sys.query_store_runtime_stats s
  join {db}.sys.query_store_plan p on p.plan_id = s.plan_id
  where s.last_execution_time >= dateadd(day, -{days}, sysutcdatetime())
  group by p.query_id
) r
join {db}.sys.query_store_query q on q.query_id = r.query_id
join {db}.sys.query_store_query_text t on t.query_text_id = q.query_text_id"""
JOBS = """
select j.name as job, s.step_name, s.database_name, s.command, j.enabled,
  (select string_agg(c.name, ', ') within group (order by c.name)
   from msdb.dbo.sysjobschedules k
   join msdb.dbo.sysschedules c on c.schedule_id = k.schedule_id
   where k.job_id = j.job_id) as schedule
from msdb.dbo.sysjobs j
join msdb.dbo.sysjobsteps s on s.job_id = j.job_id
where s.subsystem = 'TSQL'
order by j.name, s.step_id"""
DESCRIBE = """
select name, system_type_name, is_nullable
from sys.dm_exec_describe_first_result_set({batch}, null, 0)
where error_number is null and is_hidden = 0
order by column_ordinal"""


def quoted(name: str) -> str:
    """Return a name in brackets."""
    return f"[{name.replace(']', ']]')}]"


def text_value(value: str) -> str:
    """Return a text as a T-SQL literal."""
    return "N'" + value.replace("'", "''") + "'"


class _Server:
    """Runs the queries and turns every failure into a warning."""

    def __init__(self, connector: Connector) -> None:
        self.connector = connector
        self.warnings: list[str] = []

    def rows(self, sql: str, what: str) -> list[tuple[Any, ...]]:
        """Return the rows, or none and a warning that names what is missing."""
        try:
            found = self.connector.query(sql, max_rows=MAX_ROWS)
        except HarnessError as error:
            self.warnings.append(f"{what} could not be read: {error}")
            return []
        if found.truncated:
            self.warnings.append(f"{what}: only the first {MAX_ROWS} rows were read.")
        return list(found.rows)


def read_server(connector: Connector, name: str, context: ExtractorContext) -> Estate:
    """Read all databases of the server that the login can open."""
    server = _Server(connector)
    databases = []
    # Without this list there is nothing to scan, so here an error is an error.
    for database, allowed in connector.query(DATABASES, max_rows=MAX_ROWS).rows:
        if allowed:
            databases.append(database)
        else:
            server.warnings.append(f"The login cannot open the database `{database}`.")
    definitions: list[Definition] = []
    dates: dict[str, tuple[str, str]] = {}
    for database in databases:
        definitions += _tables(server, database)
        definitions += _modules(server, database, dates)
        server.warnings += not_read(
            f"{'trigger' if kind == 'TR' else 'synonym'} `{database}.{schema}.{name}`"
            for schema, name, kind in server.rows(
                OTHERS.format(db=quoted(database)), f"Triggers and synonyms of `{database}`"
            )
        )
    if not definitions:
        raise InfrastructureError(
            f"Connection `{name}` shows no objects. The login needs VIEW DEFINITION."
        )
    catalog = SchemaCatalog(definitions)
    server.warnings += [
        f"`{item.database}`: a definition cannot be read: {item.text[:60]!r}"
        for item in catalog.unread
    ]
    usage = _usage(server, databases, catalog)
    if context.usage is not None:
        more, notes = read_usage(context.root, context.usage, catalog)
        usage |= more
        server.warnings += notes
    jobs = tuple(
        Job(job, step, database or "master", command, schedule, bool(enabled))
        for job, step, database, command, enabled, schedule in server.rows(JOBS, "SQL Agent jobs")
        if command
    )
    return Estate(
        kind="sqlserver",
        mode="live",
        connection=name,
        definitions=tuple(definitions),
        usage=usage,
        jobs=jobs,
        dates=dates,
        warnings=tuple(server.warnings),
    )


def _modules(
    server: _Server, database: str, dates: dict[str, tuple[str, str]]
) -> Iterator[Definition]:
    db = quoted(database)
    allowed = server.rows(MAY_READ.format(name=text_value(db)), f"Permissions in `{database}`")
    if allowed and not allowed[0][0]:
        server.warnings.append(
            f"The login has no VIEW DEFINITION in `{database}`, so objects may be missing."
        )
    for schema, name, kind, created, modified, text in server.rows(
        MODULES.format(db=db), f"Objects of `{database}`"
    ):
        full = f"{database}.{schema}.{name}"
        if text is None:
            why = "CLR code" if kind in ("FS", "FT", "PC") else "encrypted, or not allowed"
            server.warnings.append(f"`{full}` has no readable definition ({why}).")
            continue
        dates[full.lower()] = (_day(created), _day(modified))
        yield definition(database, text)


def _tables(server: _Server, database: str) -> Iterator[Definition]:
    """Yield a CREATE TABLE for every table, so that types are inferred as from scripts."""
    tables: dict[tuple[str, str], list[str]] = {}
    for schema, table, column, kind, length, precision, scale, nullable in server.rows(
        COLUMNS.format(db=quoted(database)), f"Tables of `{database}`"
    ):
        null = "null" if nullable else "not null"
        written = f"  {quoted(column)} {column_type(kind, length, precision, scale)} {null}"
        tables.setdefault((schema, table), []).append(written)
    for (schema, table), columns in tables.items():
        body = ",\n".join(columns)
        yield Definition(database, f"CREATE TABLE {quoted(schema)}.{quoted(table)} (\n{body}\n)")


def column_type(kind: str, length: int, precision: int, scale: int) -> str:
    """Write a type with its sizes. `sys.columns` counts bytes, and -1 means max."""
    if kind in ("char", "varchar", "binary", "varbinary"):
        return f"{kind}({'max' if length == -1 else length})"
    if kind in ("nchar", "nvarchar"):
        return f"{kind}({'max' if length == -1 else length // 2})"
    if kind in ("decimal", "numeric"):
        return f"{kind}({precision},{scale})"
    if kind in ("datetime2", "datetimeoffset", "time"):
        return f"{kind}({scale})"
    return kind


def _day(value: Any) -> str:
    return value.strftime("%Y-%m-%d") if isinstance(value, date | datetime) else str(value)[:10]


def _usage(server: _Server, databases: list[str], catalog: SchemaCatalog) -> dict[str, Usage]:
    """Return the runs that the server still remembers. They are estimates.

    An object without a trace stays unknown: the cache forgets, and the Query Store is often off.
    """
    started = server.rows(STARTED, "The start time of the server")
    since = _day(started[0][0]) if started else "its last start"
    server.warnings.append(
        f"The server remembers runs since {since} at best, and it forgets some of them. Counts "
        "are estimates, and an object without a count is unknown, not unused."
    )
    seen: dict[str, list[tuple[int, str]]] = {}

    def add(found: dict[str, tuple[int, str]]) -> None:
        for name, entry in found.items():
            seen.setdefault(name, []).append(entry)

    add(
        {
            f"{database}.{schema}.{name}".lower(): (int(runs), _day(last))
            for database, schema, name, runs, last in server.rows(
                CACHED.format(days=PERIOD), "Procedure statistics"
            )
            if database and schema and name
        }
    )
    texts = server.rows(CACHED_TEXTS.format(days=PERIOD), "Query statistics")
    add(_from_texts(((db, text, runs, last) for db, text, runs, last in texts if db), catalog))
    for database in databases:
        rows = server.rows(
            STORED.format(db=quoted(database), name=text_value(database), days=PERIOD),
            f"The Query Store of `{database}`",
        )
        objects: dict[str, tuple[int, str]] = {}
        for schema, name, _, runs, last in rows:
            if name:
                key = f"{database}.{schema}.{name}".lower()
                # One row per statement of the object: the one that ran most often counts.
                before = objects.get(key, (0, ""))
                objects[key] = (max(before[0], int(runs)), max(before[1], _day(last)))
        add(objects)
        add(_from_texts(((database, t, r, d) for _, _, t, r, d in rows if t), catalog))
    return {
        name: Usage(max(runs for runs, _ in entries), max(day for _, day in entries))
        for name, entries in seen.items()
    }


def _from_texts(
    rows: Iterator[tuple[str, str, int, Any]], catalog: SchemaCatalog
) -> dict[str, tuple[int, str]]:
    """Count the queries that name a view or function, because a view has no count of its own."""
    found: dict[str, tuple[int, str]] = {}
    for database, text, runs, last in rows:
        for name in catalog.mentioned(text, database):
            before = found.get(name.lower(), (0, ""))
            found[name.lower()] = (before[0] + int(runs), max(before[1], _day(last)))
    return found


def describe(connector: Connector, name: str, kind: str) -> tuple[ResultColumn, ...]:
    """Return the first result set as the server sees it, or nothing when it cannot tell.

    It cannot for a procedure with temp tables or dynamic SQL, nor for a function.
    """
    if kind == "function":
        return ()
    full = ".".join(quoted(part) for part in name.split(".", 2))
    batch = f"exec {full}" if kind == "procedure" else f"select * from {full}"  # noqa: S608
    try:
        rows = connector.query(DESCRIBE.format(batch=text_value(batch)), max_rows=MAX_ROWS).rows
    except HarnessError:
        return ()
    return tuple(
        ResultColumn(column or NO_NAME, str(kind_).replace("numeric(", "decimal("), bool(nullable))
        for column, kind_, nullable in rows
        if kind_
    )
