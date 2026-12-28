"""Compiles a report spec, its ports and its parameters into a job (SPEC 40.1)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.reporting import (
    Block,
    Dataset,
    PivotBlock,
    ReportParameter,
    ReportSpec,
)
from harness.core.parity.masked import masked_columns
from harness.core.project import Project, custom_property, find
from harness.core.report.fields import check_fields, check_names, hidden_names
from harness.core.report.metric import METRIC, Port, metric_dataset, target_ports
from harness.core.report.models import (
    BlockJob,
    Column,
    DatasetJob,
    PageJob,
    ParameterJob,
    ReportJob,
    Source,
)
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.datasets import filtered, in_order, output_names, read_columns, showing
from harness.core.sql.files import catalog_of, dialect_of, render_text
from harness.core.sql.shape import shape_of
from harness.core.transform.columns import database_of
from harness.core.transform.job import TIMEZONE, read_input
from harness.core.transform.lookup import column_names, contract_of, server_of
from harness.core.transform.schemas import Prefixes, default_binding
from harness.errors import CheckFailedError, ConfigError

ENGINE = "duckdb"  # the reference engine, which also runs in browsers
TABLE = "${TABLE}"  # stands for the relation in the condition of a shape


def read_report(project: Project, report_id: str) -> ReportSpec:
    """Return a report spec, or explain why it cannot be used."""
    found = project.by_id("report").get(report_id)
    if found is None:
        known = ", ".join(sorted(project.ids("report"))) or "none"
        raise ConfigError(f"Unknown report `{report_id}`. Known: {known}.")
    try:
        return ReportSpec.model_validate(found.data)
    except ValidationError as error:
        raise ConfigError(f"{found.path} is not valid. Run: harness lint") from error


def compile_report(
    project: Project,
    config: ProjectConfig,
    report_id: str,
    env: str = "dev",
    *,
    platform: str | None = None,
    binding: str | None = None,
    prefix: Prefixes | None = None,
    parameters: Mapping[str, Any] | None = None,
) -> ReportJob:
    """Join a spec with the relations of its ports and the values of its parameters.

    `binding` is the transform binding that built the marts. `prefix` replaces the schema prefixes,
    for the sandbox of a migration (`harness verify`).
    """
    spec = read_report(project, report_id)
    check_names(spec)
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    platform = platform or str(environment.platform)
    binding = binding or default_binding(config, platform)
    chosen = _parameters(spec, parameters or {})
    literals = {item.name: (item.type, item.value) for item in chosen}
    ports = target_ports(project)
    datasets, databases = [], set()
    masked: set[str] = set()
    copies: dict[str, str] = {}
    for dataset in spec.datasets:
        port, text = _query(project, spec, dataset, ports)
        contract = contract_of(project, port.contract)
        _check_query(project, spec, dataset, port, contract, text)
        found = read_input(
            project, config, env, binding, platform, port.name, port.contract, prefix
        )
        used = read_columns(text)
        source = Source(
            alias=port.name,
            port=port.ref,
            contract=port.contract,
            schema_name=found.schema_name,
            name=found.name,
            columns=tuple(name for name in column_names(contract) if name in used),
            copy_name=_copy_name(copies, port.name, f"{found.schema_name}.{found.name}"),
        )
        zone = custom_property(contract, TIMEZONE)
        timezone = zone if isinstance(zone, str) else None
        kinds = _kinds(contract)
        query = in_order(text)
        masked |= showing(text, masked_columns(project, contract))
        datasets.append(
            DatasetJob(
                name=dataset.name,
                source=source,
                query=query,
                sql=render_text(
                    project, query, platform, {port.name: source.relation}, timezone, literals
                ),
                template=_template(project, query, source, timezone, chosen),
                columns=tuple(Column(name, kinds.get(name)) for name in output_names(text)),
                timezone=timezone,
                shape=shape_of(
                    _template(project, query, source, timezone, chosen, platform),
                    dialect_of(project, platform),
                    TABLE,
                ),
            )
        )
        databases.add(database_of(server_of(contract, platform), platform))
    if len(databases) > 1:
        raise ConfigError(f"{spec.id}: its ports live in {len(databases)} databases, not in one.")
    by_name = {item.name: item for item in datasets}
    pages = tuple(
        PageJob(
            name=page.name,
            titles={"en": page.title_en, "vi": page.title_vi},
            blocks=tuple(
                _block(project, spec, page.name, number, block, by_name, platform, chosen)
                for number, block in enumerate(page.blocks, 1)
            ),
        )
        for page in spec.pages
    )
    job = ReportJob(
        id=spec.id,
        titles={"en": spec.title_en, "vi": spec.title_vi},
        owner=spec.owner,
        audience=tuple(spec.audience),
        env=env,
        platform=platform,
        database=databases.pop(),
        parameters=chosen,
        datasets=tuple(datasets),
        pages=pages,
        formatting=spec.formatting,
        binding_hints=dict(spec.binding_hints),
    )
    check_fields(job)
    return replace(job, hidden=hidden_names(job, masked))


def _query(
    project: Project, spec: ReportSpec, dataset: Dataset, ports: Mapping[str, Port]
) -> tuple[Port, str]:
    if dataset.from_ == METRIC:
        return metric_dataset(project, spec.id, dataset)
    port = ports.get(dataset.from_)
    if port is None:
        raise ConfigError(
            f"{spec.id}, dataset `{dataset.name}`: `{dataset.from_}` is no output port of a "
            "target product (RPT-001)."
        )
    return port, str(dataset.select)


def _check_query(
    project: Project,
    spec: ReportSpec,
    dataset: Dataset,
    port: Port,
    contract: Mapping[str, Any],
    text: str,
) -> None:
    where = f"{project.by_id('report')[spec.id].path}#datasets.{dataset.name}"
    zone = custom_property(contract, TIMEZONE)
    timezone = zone if isinstance(zone, str) else None
    _check_canonical(project, spec, where, port.name, text, timezone, _kinds(contract))
    known = {*column_names(contract), *output_names(text)}
    if unknown := sorted(read_columns(text) - known):
        raise CheckFailedError(f"{where}: `{port.contract}` has no column `{unknown[0]}`.")


def _check_canonical(
    project: Project,
    spec: ReportSpec,
    where: str,
    alias: str,
    text: str,
    timezone: str | None,
    kinds: Mapping[str, str],
) -> None:
    context = SqlContext(
        path=where,
        layer="report",
        aliases=frozenset({alias}),
        parameters=frozenset(item.name for item in spec.parameters),
        functions=catalog_of(project),
        business_timezone=timezone,
        columns=kinds,
    )
    if findings := check_sql(text, context):
        raise CheckFailedError(
            f"{where} fails NEU-002: {findings[0].message} ({len(findings)} findings)"
        )


def _kinds(contract: Mapping[str, Any]) -> dict[str, str]:
    return {
        str(item["name"]): str(item.get("logicalType"))
        for _, item in find(contract, "schema.*.properties.*")
        if isinstance(item, dict) and "name" in item
    }


def _block(
    project: Project,
    spec: ReportSpec,
    page: str,
    number: int,
    block: Block,
    datasets: Mapping[str, DatasetJob],
    platform: str,
    parameters: tuple[ParameterJob, ...],
) -> BlockJob:
    """Name a block, and write the SQL of a pivot that filters its dataset."""
    name = block.name or f"{block.type}_{number}"
    if not isinstance(block, PivotBlock) or not block.filters:
        return BlockJob(page, name, block)
    data = datasets.get(block.dataset)
    if data is None:
        raise ConfigError(f"{spec.id}: `{page}/{name}` reads `{block.dataset}`, no dataset.")
    where = f"{project.by_id('report')[spec.id].path}#{page}/{name}.filters"
    kinds = {column.name: column.kind for column in data.columns if column.kind}
    for condition in block.filters:
        text = f"select {data.columns[0].name} from {data.name} where {condition}"  # noqa: S608
        _check_canonical(project, spec, where, data.name, text, data.timezone, kinds)
    query = in_order(filtered(data.query, block.filters))
    relations = {data.source.alias: data.source.relation}
    literals = {item.name: (item.type, item.value) for item in parameters}
    sql = render_text(project, query, platform, relations, data.timezone, literals)
    template = _template(project, query, data.source, data.timezone, parameters)
    return BlockJob(page, name, block, query, sql, template)


def _copy_name(copies: dict[str, str], port: str, relation: str) -> str:
    """Name the copy of a relation after its port. Ports of two products may have one name."""
    if relation not in copies:
        name, number = port, 2
        while name in copies.values():
            name, number = f"{port}_{number}", number + 1
        copies[relation] = name
    return copies[relation]


def _template(
    project: Project,
    query: str,
    source: Source,
    timezone: str | None,
    parameters: tuple[ParameterJob, ...],
    platform: str = ENGINE,
) -> str:
    marks = {item.name: (item.type, f"__param_{item.name}__") for item in parameters}
    relations = {source.alias: f"ports.{source.copy_name}"}
    return render_text(project, query, platform, relations, timezone, marks)


def _parameters(spec: ReportSpec, given: Mapping[str, Any]) -> tuple[ParameterJob, ...]:
    if unknown := sorted(set(given) - {item.name for item in spec.parameters}):
        known = ", ".join(item.name for item in spec.parameters) or "none"
        raise ConfigError(f"{spec.id} has no parameter `{unknown[0]}`. Known: {known}.")
    return tuple(_parameter(spec, item, given) for item in spec.parameters)


def _parameter(spec: ReportSpec, item: ReportParameter, given: Mapping[str, Any]) -> ParameterJob:
    if item.default is None:
        raise ConfigError(f"{spec.id}: the parameter `{item.name}` has no default.")
    options = None
    if item.allowed_values_from is not None:
        dataset, _, column = item.allowed_values_from.partition(".")
        options = (dataset, column)
    where = f"{spec.id}: the parameter `{item.name}`"
    return ParameterJob(
        name=item.name,
        type=item.type,
        value=typed(where, item.type, given.get(item.name, item.default)),
        default=typed(where, item.type, item.default),
        description=item.description,
        options=options,
    )


def typed(where: str, kind: str, value: Any) -> Any:
    """Return a parameter value, which may come as text, in its logical type."""
    try:
        if kind == "string" and value is not None:
            return str(value)
        if kind == "integer" and not isinstance(value, bool):
            return int(str(value))
        if kind == "number" and not isinstance(value, bool):
            number = Decimal(str(value))
            if number.is_finite():
                return float(number)
        if kind == "boolean" and str(value).lower() in ("true", "false"):
            return str(value).lower() == "true"
        if kind == "date":
            return dt.date.fromisoformat(str(value)).isoformat()
        if kind == "timestamp":
            return dt.datetime.fromisoformat(str(value)).isoformat(sep=" ")
    except (ValueError, InvalidOperation):
        pass
    raise ConfigError(f"{where} is a {kind}, and `{value}` is none.")
