"""Compiles a transform spec, its contracts and its inputs into a job (SPEC 5.6)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.transform import TransformSpec
from harness.core.ingestion.job import read_typemap
from harness.core.ingestion.types import ColumnKind, parse_type, physical_type
from harness.core.project import Project, custom_property, find
from harness.core.sql.check import BUSINESS_TIMEZONE, UNKNOWN_MEMBER
from harness.core.sql.files import check_file, render_text, render_with
from harness.core.transform.calendar import HOLIDAY_DATE, HOLIDAY_NAME, calendar_sql
from harness.core.transform.lookup import (
    builder_of,
    column_names,
    contract_of,
    inputs_of,
    read_transform,
    server_of,
)
from harness.core.transform.models import Input, Lookback, OutputColumn, TransformJob, Window
from harness.core.transform.patterns import calendar_of, check_pattern, history_of, upsert_of
from harness.errors import CheckFailedError, ConfigError

TIMEZONE = "harness.businessTimezone"
KINDS: tuple[str, ...] = ColumnKind.__value__.__args__


@dataclass(frozen=True, slots=True)
class Prefixes:
    """Schema prefixes of a sandbox: what transforms write, and the tables they read."""

    outputs: str
    tables: str


def default_binding(config: ProjectConfig, platform: str) -> str:
    """Return the transform binding that `harness.yaml` prefers on a platform."""
    layer = config.bindings.transform
    names = layer.by_platform.get(platform, layer.default)
    if not names:
        raise ConfigError("harness.yaml names no transform binding.")
    return names[0]


def schema_prefix(config: ProjectConfig, env: str, binding: str, platform: str) -> str:
    """Return the prefix of the schemas a binding writes to.

    The preferred binding writes to the schemas of the environment. Any other one writes to a
    sandbox of its own, so that both can be built and compared side by side.
    """
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    if binding == default_binding(config, platform):
        return str(environment.schema_prefix)
    return f"{config.sandbox.pattern.format(id_lower=binding.lower())}_"


def compile_job(
    project: Project,
    config: ProjectConfig,
    transform_id: str,
    env: str = "dev",
    binding: str | None = None,
    platform: str | None = None,
    prefix: Prefixes | None = None,
) -> TransformJob:
    """Join a spec with its contracts and the relations of its inputs.

    `platform` replaces the one of the environment, for planning. `prefix` replaces the schema
    prefixes of outputs and of the tables read, for the sandbox of a migration (`harness verify`).
    """
    spec = read_transform(project, transform_id)
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    platform = platform or str(environment.platform)
    binding = binding or default_binding(config, platform)
    if spec.output.contract is None:
        raise ConfigError(f"{spec.id}: name the output contract, so the result can be checked.")
    contract = contract_of(project, spec.output.contract)
    schema, name = compile_relation(project, config, spec.id, env, binding, platform, prefix)
    inputs = tuple(
        _input(project, config, env, binding, platform, alias, str(target), prefix)
        for alias, target in sorted(inputs_of(spec.model_dump(mode="json")).items())
    )
    relations = {item.alias: item.relation for item in inputs}
    sql = select_sql(project, spec, contract, platform, relations)
    query = select_sql(project, spec, contract, platform, {})
    job = TransformJob(
        id=spec.id,
        layer=spec.layer,
        pattern=spec.pattern,
        description=spec.description,
        env=env,
        binding=binding,
        platform=platform,
        database=_database(contract, platform),
        schema_name=schema,
        name=name,
        contract=spec.output.contract,
        materialization=spec.materialization,
        columns=tuple(_columns(project, spec, contract, platform)),
        grain=tuple(spec.grain),
        keys=tuple(spec.keys or ()),
        snapshot_period=spec.snapshot_period,
        inputs=inputs,
        sql=sql,
        query=query,
        incremental=_window(spec),
        upsert=upsert_of(spec),
        history=history_of(spec),
        weight=spec.weight,
        calendar=calendar_of(spec),
        week_start=_week_start(project, spec),
        physical=spec.physical.model_dump(mode="json", exclude_defaults=True)
        if spec.physical
        else None,
        owner=spec.owner,
        binding_hints=dict(spec.binding_hints),
    )
    _check(job)
    return job


def _check(job: TransformJob) -> None:
    """Refuse what cannot work, whatever the binding."""
    names = [column.name for column in job.columns]
    if missing := [key for key in job.grain if key not in names]:
        raise ConfigError(f"{job.id}: the grain names `{missing[0]}`, which is no output column.")
    check_pattern(job)
    window = job.incremental
    if window is None:
        return
    if window.cursor not in names:
        # Q-041: the window filters the result of the query, so the cursor is an output column.
        raise ConfigError(f"{job.id}: the cursor `{window.cursor}` is no output column (Q-041).")
    kind = next(column.kind for column in job.columns if column.name == window.cursor)
    if kind not in ("date", "timestamp"):
        raise ConfigError(f"{job.id}: the cursor `{window.cursor}` must be a date or a timestamp.")
    if not window.unique_key:
        # TRF-005; `append` uses the key to skip rows of the lookback it already holds (Q-042).
        raise ConfigError(f"{job.id}: `{window.strategy}` needs `incremental.unique_key`.")
    if missing := [key for key in window.unique_key if key not in names]:
        raise ConfigError(f"{job.id}: `unique_key` names `{missing[0]}`, no output column.")
    nullable = {column.name for column in job.columns if column.nullable}
    if empty := [key for key in window.unique_key if key in nullable]:
        # A null key never matches, so a changed row would be added a second time.
        raise ConfigError(f"{job.id}: `unique_key` column `{empty[0]}` must be required.")
    if window.strategy == "merge" and set(window.unique_key) != set(job.grain):
        raise ConfigError(f"{job.id}: `merge` needs `unique_key` equal to the grain.")
    if job.pattern == "fact_periodic_snapshot":
        if window.strategy == "append":
            raise ConfigError(
                f"{job.id}: a periodic snapshot is rebuilt or merged by period, which `append` "
                "cannot do."
            )
        period = period_column(job)
        if period is not None and period not in window.unique_key:
            raise ConfigError(
                f"{job.id}: a periodic snapshot is rebuilt or merged by period, so "
                f"`incremental.unique_key` must hold `{period}`."
            )


def _week_start(project: Project, spec: TransformSpec) -> Literal["monday", "sunday"]:
    """Return the first day of the week: that of the calendar it reads, else Monday (Q-043)."""
    if spec.pattern == "calendar":
        return spec.week_start or "monday"
    found = set()
    for target in spec.inputs.values():
        builder = builder_of(project, str(target))
        data = project.by_id("transform")[builder].data if builder else {}
        if data.get("pattern") == "calendar":
            found.add(data.get("week_start"))
    if len(found) > 1:
        raise ConfigError(f"{spec.id}: it reads calendars whose weeks start on different days.")
    return "sunday" if found == {"sunday"} else "monday"


def period_column(job: TransformJob) -> str | None:
    """Return the grain column that holds the period of a periodic snapshot, when it is known.

    `snapshot_period` names a unit, not a column (Q-043). When the grain holds exactly one date
    column, that column is the period: every value of it must be the first day of its period
    (checked on the built rows), and an incremental snapshot replaces rows by it. A period held
    as text, such as `2026-01`, is not checked.
    """
    kinds = {column.name: column.kind for column in job.columns}
    dates = [name for name in job.grain if kinds.get(name) == "date"]
    return dates[0] if len(dates) == 1 else None


def _window(spec: TransformSpec) -> Window | None:
    block = spec.incremental
    if block is None:
        return None
    if block.cursor is None:
        raise ConfigError(f"{spec.id}: an incremental transform needs `incremental.cursor`.")
    lookback = block.cursor.lookback
    return Window(
        strategy=block.strategy,
        unique_key=tuple(block.unique_key),
        cursor=block.cursor.column,
        lookback=Lookback(value=lookback.value, unit=lookback.unit) if lookback else None,
    )


def select_sql(
    project: Project,
    spec: TransformSpec,
    contract: Mapping[str, Any],
    platform: str,
    relations: Mapping[str, str],
) -> str:
    """Render the SELECT of a transform. An alias without a relation is kept as it is."""
    if spec.pattern == "calendar":
        return _calendar(project, spec, contract, platform, relations)
    if spec.sql is None:
        raise ConfigError(f"{spec.id}: the spec names no `sql` file.")
    folder = project.by_id("transform")[spec.id].folder
    path = f"{folder}/{spec.sql}" if folder else spec.sql
    if findings := check_file(project, path):
        raise CheckFailedError(
            f"{path} fails NEU-002: {findings[0].message} ({len(findings)} findings); run "
            f"`harness sql check {path}`."
        )
    zone = custom_property(contract, TIMEZONE)
    parameters: dict[str, tuple[str, Any]] = {}
    if spec.unknown_member is not None:
        kind = "integer" if isinstance(spec.unknown_member, int) else "string"
        parameters[UNKNOWN_MEMBER] = (kind, spec.unknown_member)
    for name, parameter in spec.parameters.items():
        if name in (BUSINESS_TIMEZONE, UNKNOWN_MEMBER):
            continue
        if parameter.default is None:
            raise ConfigError(f"{spec.id}: the parameter `{name}` has no default to build with.")
        parameters[name] = (parameter.type, parameter.default)
    timezone = zone if isinstance(zone, str) else None
    return render_with(project, path, platform, relations, timezone, parameters)


def _calendar(
    project: Project,
    spec: TransformSpec,
    contract: Mapping[str, Any],
    platform: str,
    relations: Mapping[str, str],
) -> str:
    """Generate the SQL of a calendar, with the columns of its contract."""
    holidays = contract_of(project, str(spec.holidays_ref))
    for name in (HOLIDAY_DATE, HOLIDAY_NAME):
        if name not in column_names(holidays):
            raise ConfigError(
                f"{spec.id}: `{spec.holidays_ref}` has no column `{name}`. A calendar reads "
                f"`{HOLIDAY_DATE}` and `{HOLIDAY_NAME}` (core pack, `ref.core.holidays`)."
            )
    text = calendar_sql(spec, column_names(contract))
    return render_text(project, text, platform, relations, None, {})


def _columns(
    project: Project, spec: TransformSpec, contract: Mapping[str, Any], platform: str
) -> Iterator[OutputColumn]:
    """Return the columns of the output contract with their types on the platform."""
    typemap = read_typemap(project, platform)
    tables = contract.get("schema") or []
    if not tables:
        raise ConfigError(f"{spec.id}: the contract `{spec.output.contract}` declares no columns.")
    for _, item in find(tables[0], "properties.*"):
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        logical = str(item.get("logicalType"))
        if logical not in KINDS:
            raise ConfigError(
                f"{spec.id}: `{item['name']}` is of type {logical}, which transforms cannot build."
            )
        declared = parse_type(str(item.get("physicalType") or ""))
        number = declared is not None and declared.kind == "number" and logical == "number"
        precision = declared.precision if number and declared else None
        scale = declared.scale if number and declared else None
        text, _, _ = physical_type(typemap, logical, precision, scale)  # type: ignore[arg-type]
        yield OutputColumn(
            name=str(item["name"]),
            kind=logical,  # type: ignore[arg-type]
            type=text,
            nullable=not item.get("required", False),
        )


def _input(
    project: Project,
    config: ProjectConfig,
    env: str,
    binding: str,
    platform: str,
    alias: str,
    target: str,
    prefix: Prefixes | None = None,
) -> Input:
    """Find the relation an alias reads: a transform's output, or a table with a server."""
    builder = builder_of(project, target)
    if builder is not None:
        upstream = compile_relation(project, config, builder, env, binding, platform, prefix)
        return Input(
            alias=alias,
            relation=f"{upstream[0]}.{upstream[1]}",
            schema_name=upstream[0],
            name=upstream[1],
            transform=builder,
            model=upstream[1],
        )
    contract = contract_of(project, target)
    server = server_of(contract, platform)
    if server is None or not server.get("schema"):
        raise ConfigError(
            f"`{alias}` reads `{target}`, which no transform builds and which has no "
            f"{platform} server with a schema."
        )
    environment = getattr(config.environments, env)
    tables = contract.get("schema") or [{}]
    name = str(tables[0].get("physicalName") or tables[0].get("name") or target)
    tables_prefix = prefix.tables if prefix is not None else environment.schema_prefix
    schema = f"{tables_prefix}{server['schema']}"
    return Input(alias=alias, relation=f"{schema}.{name}", schema_name=schema, name=name)


def compile_relation(
    project: Project,
    config: ProjectConfig,
    transform_id: str,
    env: str,
    binding: str,
    platform: str,
    prefix: Prefixes | None = None,
) -> tuple[str, str]:
    """Return the schema and the name a transform writes to, without compiling its SQL.

    The schema is the one of the output contract's server on the platform, else the layer.
    """
    spec = read_transform(project, transform_id)
    contract = contract_of(project, spec.output.contract) if spec.output.contract else {}
    server = server_of(contract, platform)
    schema = str(server.get("schema") or spec.layer) if server else spec.layer
    written = (
        prefix.outputs if prefix is not None else schema_prefix(config, env, binding, platform)
    )
    return f"{written}{schema}", spec.output.name


def _database(contract: Mapping[str, Any], platform: str) -> str:
    server = server_of(contract, platform)
    if server and (server.get("database") or server.get("catalog")):
        return str(server.get("database") or server.get("catalog"))
    return ".local/target.duckdb" if platform == "duckdb" else ""
