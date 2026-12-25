"""V8, metric conformance: a mart column with `harness.metricRef` must give what the metric gives.

For each fixture of the metric, the rows of its reference entity are mapped onto the `in.*`
contracts that implement the entity (`harness.implementsReference`) through `harness.columnMap`
(D-054). The transforms from those inputs to the mart run as canonical SQL on the reference engine,
in memory, and the mart column is compared with the fixture's `expected` rows (SPEC 11).

The mart is rarely at the metric's grain (a fixture by day, a mart by month and region), so the
comparison is at fixture-total level: the sum of the mart column for sum and count measures, its
min or max for min and max. A non-additive metric is compared only when the mart has one row
(Q-088).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.artifacts.knowledge import FixtureTolerance
from harness.core.connect import open_database
from harness.core.ingestion.job import read_typemap
from harness.core.ingestion.types import physical_type
from harness.core.parity.values import number_of
from harness.core.project import Project, custom_property
from harness.core.refdata.data import refdata_named
from harness.core.refdata.load import checked_table, refdata_columns
from harness.core.semantic.fixtures import close, plain, typed
from harness.core.semantic.job import KINDS
from harness.core.semantic.metrics import Fixture, ResolvedMetric, parse_ref
from harness.core.transform.job import select_sql
from harness.core.transform.lookup import builder_of, inputs_of, read_transform
from harness.core.transform.patterns import history_of
from harness.errors import ConfigError

METRIC_REF = "harness.metricRef"
IMPLEMENTS = "harness.implementsReference"
KIND = "harness.kind"
COLUMN_MAP = "harness.columnMap"
TIMEZONE = "harness.businessTimezone"
PLATFORM = "duckdb"
ADDITIVE = ("sum", "count")
MAX_ROWS = 100_000


@dataclass(frozen=True, slots=True)
class MetricColumn:
    """A column of a mart contract that names a metric."""

    transform: str
    contract: str
    column: str
    ref: str


@dataclass(slots=True)
class CaseCheck:
    """One fixture of one metric column: the totals, or why it was not compared."""

    column: MetricColumn
    case: str
    expected: Any = None
    actual: Any = None
    passed: bool = True
    note: str | None = None


@dataclass(slots=True)
class Inputs:
    """The in-memory tables of one fixture: by contract id, the table and its rows."""

    tables: dict[str, str] = field(default_factory=dict)
    skipped: str | None = None


def metric_columns(project: Project, transform_ids: Sequence[str]) -> list[MetricColumn]:
    """The mart columns with `harness.metricRef` of these transforms, in transform order."""
    found = []
    transforms = project.by_id("transform")
    contracts = project.by_id("contract")
    for name in transform_ids:
        spec = transforms[name].data
        if spec.get("layer") != "mart":
            continue
        contract_id = str((spec.get("output") or {}).get("contract") or "")
        contract = contracts.get(contract_id)
        if contract is None:
            continue
        for column in _columns(contract.data):
            ref = custom_property(column, METRIC_REF)
            if isinstance(ref, str):
                found.append(MetricColumn(name, contract_id, str(column.get("name")), ref))
    return found


def implementers(
    project: Project, metric: ResolvedMetric, transform_id: str
) -> dict[str, list[str]]:
    """For each entity the metric reads, the `in.*` contracts the mart reads that implement it.

    A contract implements `<pack>/<entity>@<major>` of the metric's pack; another major than the
    reference contract's is a ConfigError.
    """
    entities = metric.entities()
    found: dict[str, list[str]] = {name: [] for name in entities}
    contracts = project.by_id("contract")
    for contract_id in sorted(read_by(project, transform_id)):
        artifact = contracts.get(contract_id)
        if artifact is None or custom_property(artifact.data, KIND) != "in":
            continue
        value = custom_property(artifact.data, IMPLEMENTS)
        if not isinstance(value, str) or "/" not in value:
            continue
        pack, entity, major = parse_ref(value)
        if pack != metric.pack or entity not in found:
            continue
        wanted = entities[entity].version.split(".")[0]
        if major is not None and wanted and major != wanted:
            raise ConfigError(
                f"`{contract_id}` implements `{value}`, but the reference contract "
                f"`{pack}/{entity}` is version {entities[entity].version}."
            )
        found[entity].append(contract_id)
    return found


def read_by(project: Project, transform_id: str) -> set[str]:
    """Every input a transform reads, directly or through the transforms that build its inputs."""
    seen: set[str] = set()
    done: set[str] = set()
    todo = [transform_id]
    transforms = project.by_id("transform")
    while todo:
        current = todo.pop()
        done.add(current)
        for target in (transforms[current].data.get("inputs") or {}).values():
            seen.add(str(target))
            builder = builder_of(project, str(target))
            if builder in transforms and builder not in done:
                todo.append(builder)
    return seen


def check_fixture(
    project: Project, column: MetricColumn, metric: ResolvedMetric, fixture: Fixture
) -> CaseCheck:
    """Run the transforms of the mart on the fixture and compare its column with `expected`."""
    result = CaseCheck(column, fixture.case)
    engine = open_database("v8", "duckdb:///:memory:", "duckdb", read_only=False)
    try:
        inputs = _load_inputs(project, engine, metric, fixture, column.transform)
        if inputs.skipped:
            result.note = inputs.skipped
            return result
        relation = _run_chain(project, engine, column.transform, inputs.tables, {})
        sql = f'select "{column.column}" from {relation}'  # noqa: S608 - names from contracts
        found = engine.query(sql, max_rows=MAX_ROWS)
    finally:
        engine.close()
    values = [row[0] for row in found.rows]
    expected = [row.get(metric.metric.id) for row in fixture.data.expected]
    return _compared(result, metric, values, expected, fixture.data.tolerance)


def _compared(
    result: CaseCheck,
    metric: ResolvedMetric,
    values: list[Any],
    expected: list[Any],
    tolerance: FixtureTolerance,
) -> CaseCheck:
    measure = metric.metric.measure
    agg = measure.agg if measure and metric.metric.type == "simple" else None
    if agg in ADDITIVE and None in expected and None not in values:
        # A period that cannot be computed, such as one without a rate, is no 0 (Q-121).
        result.expected, result.actual = None, _sum(values)
        result.passed = False
        return result
    if agg in ADDITIVE:
        result.expected, result.actual = _sum(expected), _sum(values)
    elif agg in ("min", "max"):
        pick = min if agg == "min" else max
        result.expected = _pick(pick, expected)
        result.actual = _pick(pick, values)
    elif len(values) <= 1 and len(expected) <= 1:
        result.expected = plain(expected[0]) if expected else None
        result.actual = plain(values[0]) if values else None
    else:
        result.note = (
            f"not compared: a {metric.metric.type} metric"
            f"{f' ({agg})' if agg else ''} does not add up over {len(values)} mart rows"
        )
        return result
    widened = tolerance
    if metric.metric.rounding is not None:
        # Both sides are sums of rounded values: half a unit per mart row and per expected row.
        step = Decimal(1).scaleb(-metric.metric.rounding.decimals) / 2
        rows = len(values) + len(expected)
        widened = FixtureTolerance(
            abs=float(Decimal(str(tolerance.abs)) + step * rows), rel=tolerance.rel
        )
    result.passed = close(result.expected, result.actual, widened)
    return result


def _sum(values: Sequence[Any]) -> Decimal:
    numbers = [number_of(plain(value)) for value in values if value is not None]
    return sum((n for n in numbers if n is not None), Decimal(0))


def _pick(pick: Any, values: Sequence[Any]) -> Any:
    present = [plain(value) for value in values if value is not None]
    return pick(present) if present else None


def _load_inputs(
    project: Project, engine: Any, metric: ResolvedMetric, fixture: Fixture, transform_id: str
) -> Inputs:
    """One table per implementing `in.*` contract, with the fixture rows mapped onto it."""
    inputs = Inputs()
    typemap = read_typemap(project, PLATFORM)
    contracts = project.by_id("contract")
    for entity, contract_ids in implementers(project, metric, transform_id).items():
        if not contract_ids and entity in metric.rate_entities():
            continue  # the mart gets amounts that are converted already (Q-121)
        if not contract_ids:
            raise ConfigError(
                f"No `in.*` input of `{transform_id}` implements `{metric.pack}/{entity}` "
                f"(`{IMPLEMENTS}`), so {metric.ref} cannot be bound to the mart."
            )
        if len(contract_ids) > 1:
            raise ConfigError(
                f"`{transform_id}` reads {', '.join(contract_ids)}, which all implement "
                f"`{metric.pack}/{entity}`: the fixture rows would count once per input."
            )
        rows = fixture.data.inputs.get(entity) or []
        for contract_id in contract_ids:
            data = contracts[contract_id].data
            mapping = custom_property(data, COLUMN_MAP)
            if not isinstance(mapping, Mapping):
                raise ConfigError(
                    f"`{contract_id}` implements `{entity}` but has no `{COLUMN_MAP}`."
                )
            skipped = _const_mismatch(mapping, rows)
            if skipped:
                inputs.skipped = f"{fixture.case}: {skipped} (D-054)"
                return inputs
            table = f"v8_{len(inputs.tables) + 1}"
            columns = _typed_columns(data, typemap)
            _create(engine, table, columns)
            reverse = {str(v): k for k, v in mapping.items() if isinstance(v, str)}
            mapped = [
                [
                    typed(row.get(reverse[name]) if name in reverse else None, kind, fixture.path)
                    for name, (kind, _) in columns.items()
                ]
                for row in rows
            ]
            if mapped:
                engine.insert(table, list(columns), mapped)
            inputs.tables[contract_id] = table
    return inputs


def _const_mismatch(mapping: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> str | None:
    """Why the fixture cannot be bound: a row whose value differs from a `{const: v}` column."""
    for name, target in sorted(mapping.items()):
        if not isinstance(target, Mapping) or "const" not in target:
            continue
        for row in rows:
            value = row.get(name)
            if value is not None and not close(value, target["const"], FixtureTolerance()):
                return (
                    f"`{name}` is {value} in a fixture row, but the input has the const "
                    f"{target['const']}; the case is skipped"
                )
    return None


def _typed_columns(contract: Mapping[str, Any], typemap: Any) -> dict[str, tuple[str, str]]:
    """Every column of a contract: its logical type and its DuckDB type."""
    found = {}
    for column in _columns(contract):
        logical = str(column.get("logicalType") or "string")
        kind = KINDS.get(logical, "string")
        found[str(column.get("name"))] = (logical, physical_type(typemap, kind, None, None)[0])
    return found


def _create(engine: Any, table: str, columns: Mapping[str, tuple[str, str]]) -> None:
    definition = ", ".join(f'"{name}" {kind}' for name, (_, kind) in columns.items())
    engine.execute(f"create table {table} ({definition})")


def _run_chain(
    project: Project, engine: Any, transform_id: str, tables: dict[str, str], done: dict[str, str]
) -> str:
    """Create the view of a transform, and first those of the transforms it reads."""
    if transform_id in done:
        return done[transform_id]
    spec = read_transform(project, transform_id)
    relations = {
        alias: _relation(project, engine, target, tables, done)
        for alias, target in inputs_of(spec.model_dump(mode="json")).items()
    }
    contract = project.by_id("contract").get(str(spec.output.contract))
    sql = select_sql(project, spec, contract.data if contract else {}, PLATFORM, relations)
    if state := history_of(spec):
        # A fixture has one state of its source: every row is an open version, valid since ever.
        flag = f', true as "{state.is_current}"' if state.is_current else ""
        sql = (
            f"select *, timestamp '0001-01-01' as \"{state.valid_from}\", "  # noqa: S608
            f'cast(null as timestamp) as "{state.valid_to}"{flag} from ({sql})'
        )
    view = f"v8_t{len(done) + 1}"
    engine.execute(f"create view {view} as {sql}")
    done[transform_id] = view
    return view


def _relation(
    project: Project, engine: Any, target: str, tables: dict[str, str], done: dict[str, str]
) -> str:
    """Where an input is read: a fixture table, a transform's view, or an empty typed table."""
    if target in tables:
        return tables[target]
    builder = builder_of(project, target)
    if builder is not None and refdata_named(project, builder) is not None:
        tables[target] = _load_refdata(project, engine, builder, f"v8_r{len(tables) + 1}")
        return tables[target]
    if builder is not None:
        return _run_chain(project, engine, builder, tables, done)
    contract = project.by_id("contract").get(target)
    if contract is None:
        raise ConfigError(f"The input `{target}` is neither a contract nor a transform.")
    table = f"v8_e{len(tables) + 1}"
    _create(engine, table, _typed_columns(contract.data, read_typemap(project, PLATFORM)))
    tables[target] = table
    return table


def _load_refdata(project: Project, engine: Any, name: str, table: str) -> str:
    """Create a reference table with its real rows: a fixture has none for it."""
    columns = refdata_columns(project, name, PLATFORM)
    _create(engine, table, {column.name: (column.kind, column.type) for column in columns})
    if rows := checked_table(project, name).rows:
        engine.insert(table, [column.name for column in columns], rows)
    return table


def _columns(contract: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        column
        for item in contract.get("schema") or []
        if isinstance(item, dict)
        for column in item.get("properties") or []
        if isinstance(column, dict)
    ]
