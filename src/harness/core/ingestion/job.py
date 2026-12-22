"""Compiles an ingestion spec, its contracts and its connection into a job."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.config import (
    ApiConnection,
    DatabaseConnection,
    FileConnection,
    ProjectConfig,
)
from harness.core.artifacts.ingestion import (
    ApiSource,
    DatabaseSource,
    FileSource,
    IngestionSpec,
)
from harness.core.artifacts.platform import Typemap
from harness.core.ingestion.models import ApiInput, Column, DatabaseInput, FileInput, Job, Target
from harness.core.ingestion.types import ColumnKind, is_float, parse_type, physical_type
from harness.core.naming import snake
from harness.core.project import Project, custom_property, find
from harness.errors import ConfigError

# Parameters of each way to page (SPEC 30): the needed ones, and the others.
PAGING: dict[str, tuple[set[str], set[str]]] = {
    "page": ({"param"}, {"start", "size_param", "size"}),
    "offset": ({"param", "limit_param", "limit"}, set()),
    "cursor": ({"param", "next_path"}, {"limit_param", "limit"}),
    "link": (set(), {"next_path"}),
}
FILE_KEYS = ("name", "checksum")
FILE_OPTIONS = {"delimiter", "encoding", "header", "sheet"}


def read_spec(project: Project, name: str) -> IngestionSpec:
    """Return an ingestion spec, or explain why it cannot be used."""
    found = project.by_id("ingest").get(name)
    if found is None:
        known = ", ".join(sorted(project.ids("ingest"))) or "none"
        raise ConfigError(f"Unknown ingestion spec `{name}`. Known: {known}.")
    try:
        return IngestionSpec.model_validate(found.data)
    except ValidationError as error:
        raise ConfigError(f"{found.path} is not valid. Run: harness lint") from error


def read_typemap(project: Project, platform: str) -> Typemap:
    """Return the type map of a platform."""
    path = f"platforms/{platform}/typemap.yaml"
    artifact = project.artifacts.get(path)
    if artifact is None:
        raise ConfigError(f"{path} does not exist.")
    try:
        return Typemap.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not valid. Run: harness lint") from error


def compile_job(
    project: Project,
    config: ProjectConfig,
    name: str,
    env: str = "dev",
    binding: str | None = None,
    platform: str | None = None,
    prefix: str | None = None,
) -> Job:
    """Join a spec with its contracts and connection.

    `binding` names a binding that runs only to be compared. It lands in a sandbox schema of its
    own. `platform` replaces the one of the environment, for planning. `prefix` replaces the
    schema prefix, for the sandbox of a migration (`harness verify`).
    """
    spec = read_spec(project, name)
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    platform = platform or environment.platform
    system = _contract(project, spec.source.contract)
    landing = _contract(project, spec.landing.contract)
    source = _source(spec, config)
    columns = _columns(spec, system, landing, read_typemap(project, platform))
    schema = f"{environment.schema_prefix}{spec.landing.naming.schema_name}"
    if binding is not None:
        sandbox = config.sandbox.pattern.format(id_lower=binding)
        schema = f"{sandbox}_{spec.landing.naming.schema_name}"
    if prefix is not None:
        schema = f"{prefix}{spec.landing.naming.schema_name}"
    names = {column.source: column.name for column in columns}
    cursor, initial = _cursor(spec), spec.load.cursor.initial_value if spec.load.cursor else None
    job = Job(
        spec=name,
        env=env,
        connection=spec.source.connection,
        source_system=_system(system),
        source=source,
        target=Target(
            platform=platform,
            database=_database(landing, platform),
            schema_name=schema,
            table=spec.landing.naming.table,
        ),
        columns=columns,
        mode=spec.load.mode,
        strategy=spec.load.strategy,
        keys=tuple(_landing_name(key, names, "load.primary_key") for key in spec.load.primary_key),
        cursor=_landing_name(cursor, names, "load.cursor") if cursor else None,
        initial=initial,
        deletes=spec.load.deletes,
        soft_delete=(
            _landing_name(spec.load.soft_delete_column, names, "load.soft_delete_column")
            if spec.load.soft_delete_column
            else None
        ),
        evolution=spec.schema_evolution,
    )
    _check(job)
    return job


def _check(job: Job) -> None:
    """Refuse a load that cannot work, whatever the binding (ING-002)."""
    if job.strategy == "merge" and not job.keys:
        raise ConfigError(f"{job.spec}: `strategy: merge` needs `load.primary_key`.")
    if job.mode == "incremental" and job.source.type != "file" and not job.cursor:
        raise ConfigError(f"{job.spec}: `mode: incremental` needs `load.cursor`.")
    if job.mode == "incremental" and job.strategy == "replace":
        raise ConfigError(
            f"{job.spec}: `strategy: replace` would drop what an incremental load does not bring."
        )
    if job.mode == "full" and job.strategy == "append":
        raise ConfigError(f"{job.spec}: `mode: full` with `append` would load every row again.")


def _contract(project: Project, name: str) -> Mapping[str, Any]:
    found = project.by_id("contract").get(name)
    if found is None:
        raise ConfigError(f"The contract `{name}` does not exist.")
    return found.data


def _properties(contract: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield the columns of the first object. A contract of one table has only one."""
    tables = contract.get("schema") or [{}]
    for _, item in find(tables[0], "properties.*"):
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            yield item


def _system(contract: Mapping[str, Any]) -> str:
    """Return the key that platform profiles use for this kind of source."""
    kind = next((str(value) for _, value in find(contract, "servers.*.type")), "custom")
    files = {"local": "files", "sftp": "files", "s3": "files", "azure": "files"}
    return files.get(kind, "postgres" if kind == "postgresql" else kind)


def _database(landing: Mapping[str, Any], platform: str) -> str:
    for _, server in find(landing, "servers.*"):
        if isinstance(server, dict) and platform in (
            server.get("type"),
            custom_property(server, "harness.platform"),
        ):
            return str(server.get("database") or server.get("catalog") or "")
    return ""


def _cursor(spec: IngestionSpec) -> str | None:
    source = spec.source
    if isinstance(source, ApiSource) and source.incremental:
        return source.incremental.cursor_field
    return spec.load.cursor.column if spec.load.cursor else None


def _landing_name(source: str, names: Mapping[str, str], where: str) -> str:
    if source not in names:
        raise ConfigError(f"`{where}` names `{source}`, which is not loaded.")
    return names[source]


def _columns(
    spec: IngestionSpec, system: Mapping[str, Any], landing: Mapping[str, Any], typemap: Typemap
) -> list[Column]:
    """Pair the source columns with the landing columns. They must agree (ING-003)."""
    targets = {str(item["name"]): item for item in _properties(landing)}
    wanted, left_out = spec.load.columns.include, set(spec.load.columns.exclude)
    columns: list[Column] = []
    known = {str(item["name"]) for item in _properties(system)}
    asked = {*left_out, *spec.load.type_overrides, *(wanted if wanted != "all" else ())}
    if unknown := sorted(asked - known):
        raise ConfigError(f"{spec.id}: {spec.source.contract} has no column `{unknown[0]}`.")
    for item in _properties(system):
        source = str(item["name"])
        if source in left_out or (wanted != "all" and source not in wanted):
            continue
        name = source if spec.landing.naming.column_case == "keep" else snake(source)
        target = targets.pop(name, None)
        if target is None:
            raise ConfigError(
                f"{spec.id}: {spec.landing.contract} has no column `{name}` for `{source}`."
            )
        columns.append(_column(spec, item, target, name, typemap))
    if targets:
        raise ConfigError(
            f"{spec.id}: no source column gives `{sorted(targets)[0]}` of {spec.landing.contract}."
        )
    return columns


def _column(
    spec: IngestionSpec, item: dict[str, Any], target: dict[str, Any], name: str, typemap: Typemap
) -> Column:
    source = str(item["name"])
    declared = item.get("physicalType")
    override = spec.load.type_overrides.get(source)
    logical = str(target.get("logicalType"))
    found = parse_type(str(override or declared or ""))
    if override and (found is None or found.kind != logical):
        raise ConfigError(f"{spec.id}: the type `{override}` of `{source}` is no {logical}.")
    if logical not in ColumnKind.__value__.__args__:
        raise ConfigError(
            f"{spec.id}: `{name}` is of type {logical}. Land it as a string that holds JSON."
        )
    precision = found.precision if found and found.kind == "number" else None
    scale = found.scale if found and found.kind == "number" else None
    text, precision, scale = physical_type(typemap, logical, precision, scale)  # type: ignore[arg-type]
    flagged = custom_property(target, "harness.controlTotal")
    origin = parse_type(str(declared or ""))
    return Column(
        source=source,
        name=name,
        kind=logical,  # type: ignore[arg-type]
        type=text,
        precision=precision,
        scale=scale,
        nullable=not target.get("required", False),
        declared=str(declared) if declared else None,
        zoned=origin.zoned if origin else None,
        rounds=bool(override and logical == "number" and is_float(str(declared or ""))),
        control_total=logical == "number" if flagged is None else bool(flagged),
    )


def _source(spec: IngestionSpec, config: ProjectConfig) -> DatabaseInput | FileInput | ApiInput:
    source, connection = spec.source, config.connections.get(spec.source.connection)
    wrong = ConfigError(
        f"{spec.id}: harness.yaml has no {source.type} connection `{source.connection}`."
    )
    if isinstance(source, DatabaseSource):
        if not isinstance(connection, DatabaseConnection):
            raise wrong
        return DatabaseInput(
            dialect=connection.dialect,
            address_ref=connection.url_secret_ref,
            default_address=connection.default_url,
            object_schema=source.object.schema_name,
            table=source.object.table,
        )
    if isinstance(source, FileSource):
        if not isinstance(connection, FileConnection):
            raise wrong
        return _file(spec.id, source, connection)
    if isinstance(source, ApiSource):
        if not isinstance(connection, ApiConnection):
            raise wrong
        return _api(spec.id, source, connection)
    raise ConfigError(f"{spec.id}: no binding loads `{source.type}` sources yet (SPEC 30).")


def _file(name: str, source: FileSource, connection: FileConnection) -> FileInput:
    options = source.options
    if unknown := sorted(set(options) - FILE_OPTIONS):
        raise ConfigError(f"{name}: unknown file option `{unknown[0]}`.")
    key = source.file_key or ["name"]
    if unknown := sorted(set(key) - set(FILE_KEYS)):
        raise ConfigError(f"{name}: `file_key` can hold {' and '.join(FILE_KEYS)}.")
    if not connection.location and not connection.location_secret_ref:
        raise ConfigError(f"{name}: the connection `{source.connection}` has no location.")
    delimiter = options.get("delimiter", ",")
    if not isinstance(delimiter, str) or len(delimiter) != 1:
        raise ConfigError(f"{name}: the option `delimiter` must be one character.")
    folder = connection.location
    if source.location and folder:
        folder = f"{folder.rstrip('/')}/{source.location.strip('/')}"
    return FileInput(
        location=folder,
        location_ref=connection.location_secret_ref,
        pattern=source.pattern,
        format=source.format,
        delimiter=delimiter,
        encoding=str(options.get("encoding", "utf-8")),
        header=options.get("header", True) is not False,
        key=tuple(key),
        archive=source.archive_after_load,
    )


def _api(name: str, source: ApiSource, connection: ApiConnection) -> ApiInput:
    if not connection.base_url and not connection.base_url_secret_ref:
        raise ConfigError(f"{name}: the connection `{source.connection}` has no address.")
    paging = source.pagination
    if paging is not None:
        needed, others = PAGING[paging.type]
        given = set(paging.params)
        if problem := sorted(needed - given) or sorted(given - needed - others):
            verb = "needs" if needed - given else "does not know"
            raise ConfigError(f"{name}: pagination `{paging.type}` {verb} `{problem[0]}`.")
    limit = source.rate_limit
    return ApiInput(
        base_url=connection.base_url,
        base_url_ref=connection.base_url_secret_ref,
        endpoint=source.endpoint,
        method=source.method,
        paging=paging.type if paging else None,
        paging_params=paging.params if paging else {},
        auth_ref=source.auth_ref or connection.auth_secret_ref,
        params=source.params,
        record_path=source.record_path,
        since_param=source.incremental.param if source.incremental else None,
        requests=limit.requests if limit else None,
        per_seconds=limit.per_seconds if limit else None,
    )
