"""Metric fixtures on the reference engine: load the inputs, compare the results (SPEC 15.3).

The inputs of a fixture become one table per reference entity, typed by the entity's contract; a
column a row leaves out is null. A result matches `expected` when it has the same rows by key
(every column but the metric's) and each value is within the fixture's tolerance.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from harness.core.artifacts.knowledge import FixtureTolerance, MetricFixture
from harness.core.connect import open_database
from harness.core.parity.values import number_of
from harness.core.semantic.models import SemanticEntity, SemanticJob
from harness.errors import ConfigError
from harness.interfaces import QueryResult

type Row = dict[str, Any]


def load_inputs(database: Path, job: SemanticJob, fixture: MetricFixture, where: str) -> None:
    """Write the inputs of a fixture into a new DuckDB file, one table per entity of the job."""
    unknown = sorted(set(fixture.inputs) - {entity.name for entity in job.entities})
    if unknown:
        raise ConfigError(f"{where}: `inputs` names {', '.join(unknown)}, which no part reads.")
    engine = open_database("semantic", f"duckdb:///{database}", "duckdb", read_only=False)
    try:
        for entity in job.entities:
            _load(engine, entity, fixture.inputs.get(entity.name) or [], where)
    finally:
        engine.close()


def _load(
    engine: Any, entity: SemanticEntity, rows: Sequence[Mapping[str, Any]], where: str
) -> None:
    columns = {column.name: column for column in entity.columns}
    definition = ", ".join(f'"{c.name}" {c.physical_type}' for c in entity.columns)
    table = ".".join(f'"{part}"' for part in entity.relation.split("."))
    engine.execute(f"create table {table} ({definition})")
    for row in rows:
        extra = sorted(set(row) - set(columns))
        if extra:
            raise ConfigError(
                f"{where}: a row of `{entity.name}` has {', '.join(extra)}, which the reference "
                "contract does not declare."
            )
    names = list(columns)
    values = [
        [typed(row.get(name), columns[name].logical_type, where) for name in names] for row in rows
    ]
    if values:
        engine.insert(table, names, values)


def typed(value: Any, logical: str, where: str) -> Any:
    """A fixture value as the Python value of its logical type."""
    if value is None:
        return None
    try:
        if logical == "date" and isinstance(value, str):
            return dt.date.fromisoformat(value)
        if logical == "timestamp" and isinstance(value, str):
            return dt.datetime.fromisoformat(value.removesuffix("Z"))
        if logical == "number" and not isinstance(value, bool):
            return Decimal(str(value))
    except (ValueError, InvalidOperation) as error:
        raise ConfigError(f"{where}: `{value}` is not a {logical}.") from error
    return value


def rows_of(result: QueryResult) -> list[Row]:
    """The rows of a result as plain values, sorted: dates as ISO text, numbers as decimals."""
    rows = [
        {name: plain(value) for name, value in zip(result.columns, row, strict=True)}
        for row in result.rows
    ]
    return sorted(rows, key=lambda row: [str(row[name]) for name in result.columns])


def plain(value: Any) -> Any:
    """A value as fixtures write it."""
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    number = number_of(value)
    return value if number is None else number


def compare(
    expected: Sequence[Mapping[str, Any]],
    actual: Sequence[Mapping[str, Any]],
    value: str,
    tolerance: FixtureTolerance,
) -> list[str]:
    """Every difference between two sets of metric rows, keyed by every column but `value`."""
    problems: list[str] = []
    want = _keyed(expected, value, "expected", problems)
    got = _keyed(actual, value, "result", problems)
    for key in sorted(want.keys() - got.keys()):
        problems.append(f"no row for {_label(key)}; expected {value} = {want[key]}")
    for key in sorted(got.keys() - want.keys()):
        problems.append(f"unexpected row for {_label(key)}: {value} = {got[key]}")
    for key in sorted(want.keys() & got.keys()):
        if not close(want[key], got[key], tolerance):
            problems.append(f"{_label(key)}: {value} is {got[key]}, expected {want[key]}")
    return problems


def close(a: Any, b: Any, tolerance: FixtureTolerance) -> bool:
    """Tell whether two values are equal within an absolute or relative tolerance."""
    x, y = number_of(plain(a)), number_of(plain(b))
    if x is None or y is None:
        return bool(plain(a) == plain(b))
    gap = abs(x - y)
    relative = Decimal(str(tolerance.rel)) * max(abs(x), abs(y))
    return gap <= Decimal(str(tolerance.abs)) or gap <= relative


type Key = tuple[tuple[str, str], ...]


def _keyed(
    rows: Sequence[Mapping[str, Any]], value: str, what: str, problems: list[str]
) -> dict[Key, Any]:
    found: dict[Key, Any] = {}
    for row in rows:
        if value not in row:
            problems.append(f"a {what} row has no `{value}` column: {dict(row)}")
            continue
        key = tuple(sorted((name, str(plain(item))) for name, item in row.items() if name != value))
        if key in found:
            problems.append(f"two {what} rows for {_label(key)}")
        found[key] = row[value]
    return found


def _label(key: Key) -> str:
    return ", ".join(f"{name} = {item}" for name, item in key) or "the only row"
