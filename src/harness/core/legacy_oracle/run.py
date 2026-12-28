"""Run the oracle of a migration for one case: what does the legacy return? (SPEC 6.6, 11.1)

1. Bind the case parameters by the types of the bundle.
2. Get the legacy answer in the mode: live, emulated, snapshot or workbook snapshot.
3. Type every value by the bundle's result set, so all modes compare value by value.
4. Apply `legacy_filter` and `postfilter` on the reference engine, remove the repeated rows that
   `deduplicate` declares, then apply `legacy_expr`.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from harness.core.connect import open_database
from harness.core.legacy_oracle import modes
from harness.core.legacy_oracle.context import MODES, Context, load_context
from harness.core.legacy_oracle.dialects import DIALECTS, LegacyDialect
from harness.core.legacy_oracle.filters import (
    TABLE,
    Shaping,
    shaping_sql,
    stand_in,
    unique_rows,
)
from harness.core.legacy_oracle.sources import RangeReader
from harness.core.project import Project
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Connector


@dataclass(frozen=True, slots=True)
class OracleResult:
    """The legacy answer of one case. Rows are sorted by every column, nulls first."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    mode: str
    as_of: dt.date | None
    gating: bool
    case: str | None


def run_oracle(
    project: Project,
    migration: str,
    case: str | None,
    *,
    mode: str | None = None,
    params: Mapping[str, Any] | None = None,
    connector: Connector | None = None,
    env: Mapping[str, str] | None = None,
    read_range: RangeReader | None = None,
) -> OracleResult:
    """Return the legacy answer of one case of `parity.cases`.

    `mode` defaults to `legacy.oracle.mode`. `connector` is the legacy server in mode `live`
    and the reference engine in mode `emulated`; by default they are opened from `harness.yaml`.
    `case` may be None in mode `workbook_snapshot`, whose data has no parameters. `params` are the
    parameters of a persona (V10); they win over those of the case.
    """
    context = load_context(project, migration, os.environ if env is None else env)
    chosen = mode or (context.oracle.mode if context.oracle else None)
    if chosen is None:
        raise ConfigError(f"{context.label} has no `legacy.oracle`; name a `--mode`.")
    if chosen not in MODES:
        raise ConfigError(f"`{chosen}` is no oracle mode. Known: {', '.join(MODES)}.")
    selected = None if chosen == "workbook_snapshot" and case is None else context.case(case)
    # The data of a workbook snapshot is already computed: it needs parameters only for a case.
    given = {**(selected.legacy_params if selected else {}), **(params or {})}
    typed, raw = _parameters(context, given) if selected else ({}, {})
    if chosen == "live":
        answer = modes.live(context, raw, connector, os.environ if env is None else env)
    elif chosen == "emulated":
        answer = modes.emulated(context, typed, connector, os.environ if env is None else env)
    elif chosen == "snapshot":
        answer = modes.snapshot(context, selected.name if selected else None)
    else:
        answer = modes.workbook(context, read_range)
    if answer.truncated:
        raise CheckFailedError(
            f"{context.label}: the legacy returned more than {context.max_rows} rows "
            "(`parity.max_rows`), counted before `legacy_filter` and `postfilter` (Q-075). "
            "Raise `parity.max_rows`, give a procedure narrower `legacy_params`, or use a "
            "`snapshot`."
        )
    columns, rows = _typed(context, answer)
    shaping = _shaping(context, selected, chosen, typed)
    keys = context.oracle.deduplicate if context.oracle else None
    if keys:
        # First of all: a filter of a case could hide one of two rows that differ (Q-122).
        rows = unique_rows(columns, rows, keys, context.label)
    if not shaping.is_empty:
        rows = _shaped(context, columns, rows, shaping)
    columns += shaping.computed(columns)
    block = context.oracle.workbook_snapshot if context.oracle else None
    in_workbook = chosen == "workbook_snapshot" and block is not None
    return OracleResult(
        columns=columns,
        rows=tuple(sorted(rows, key=_order)),
        mode=chosen,
        as_of=dt.date.fromisoformat(block.as_of) if in_workbook and block else None,
        gating=block.gating if in_workbook and block else True,
        case=selected.name if selected else None,
    )


def _dialect(context: Context) -> LegacyDialect | None:
    return DIALECTS.get(context.connection.dialect)


def _parameters(
    context: Context, given: Mapping[str, Any]
) -> tuple[dict[str, tuple[str, Any]], dict[str, Any]]:
    """Return the parameters by name without `@`: (type, value) and the plain values."""
    declared = {item.name.lstrip("@").lower(): item for item in context.bundle.parameters}
    if not context.is_procedure and given:
        raise ConfigError(
            f"{context.label}: a {context.bundle.object.type} takes no `legacy_params`; "
            "use `legacy_filter`."
        )
    unknown = sorted(name for name in given if name.lstrip("@").lower() not in declared)
    if unknown:
        known = ", ".join(item.name for item in context.bundle.parameters) or "none"
        raise ConfigError(
            f"{context.label}: `{unknown[0]}` is no parameter of the object. Known: {known}."
        )
    dialect = _dialect(context)
    values = {name.lstrip("@").lower(): value for name, value in given.items()}
    typed: dict[str, tuple[str, Any]] = {}
    raw: dict[str, Any] = {}
    for key, item in declared.items():
        name = item.name.lstrip("@")
        if key in values:
            value = values[key]
        elif item.default is not None:
            value = item.default
        else:
            raise ConfigError(f"{context.label}: the case gives no value for `{item.name}`.")
        if dialect is not None:
            value = dialect.parameter_value(value, item.type, name)
        typed[name] = (item.type, value)
        raw[name] = value
    return typed, raw


def _typed(context: Context, answer: modes.Answer) -> tuple[tuple[str, ...], list[tuple[Any, ...]]]:
    """Check the columns against the result set and give every value its legacy type."""
    columns = context.result_set.columns
    names = tuple(column.name for column in columns)
    if [name.lower() for name in answer.columns] != [name.lower() for name in names]:
        raise CheckFailedError(
            f"{context.label}: the legacy returned {', '.join(answer.columns) or 'no columns'}, "
            f"but the bundle says {', '.join(names)}. Run: harness extract {context.label}"
        )
    dialect = _dialect(context)
    if dialect is None:
        return names, [tuple(row) for row in answer.rows]
    types = [column.type for column in columns]
    return names, [
        tuple(dialect.python_value(value, kind) for value, kind in zip(row, types, strict=True))
        for row in answer.rows
    ]


def _shaping(
    context: Context, case: Any, mode: str, typed: Mapping[str, tuple[str, Any]]
) -> Shaping:
    predicates = []
    if case is not None and case.legacy_filter:  # in every mode (Q-075)
        predicates.append((f"parity.cases.{case.name}.legacy_filter", case.legacy_filter))
    if context.oracle and context.oracle.postfilter:
        predicates.append(("legacy.oracle.postfilter", context.oracle.postfilter))
    measures = context.manifest.parity.measures if context.manifest.parity else {}
    expressions = {name: item.legacy_expr for name, item in measures.items() if item.legacy_expr}
    dialect = _dialect(context)
    parameters = {
        name: (dialect.logical_type(kind) if dialect else "string", value)
        for name, (kind, value) in typed.items()
    }
    return Shaping(tuple(predicates), expressions, parameters)


def _shaped(
    context: Context, columns: tuple[str, ...], rows: list[tuple[Any, ...]], shaping: Shaping
) -> list[tuple[Any, ...]]:
    """Run the shaping SQL on the rows, in a reference engine database in memory."""
    dialect = _dialect(context)
    kinds = [column.type for column in context.result_set.columns]
    logical = [dialect.logical_type(kind) if dialect else "string" for kind in kinds]
    engine_types = [dialect.engine_type(kind) if dialect else "VARCHAR" for kind in kinds]
    sql = shaping_sql(context.project, columns, logical, shaping, context.label)
    engine = open_database("oracle", "duckdb:///:memory:", "duckdb", read_only=False)
    try:
        names = [stand_in(index) for index in range(len(columns))]
        definition = ", ".join(
            f"{name} {kind}" for name, kind in zip(names, engine_types, strict=True)
        )
        engine.execute(f"create table {TABLE} ({definition})")
        engine.insert(TABLE, names, rows)
        found = engine.query(sql, max_rows=context.max_rows)
    finally:
        engine.close()
    computed = {name.lower() for name in shaping.expressions}
    result = []
    for row in found.rows:
        values = []
        for value, name, kind in zip(row, columns, kinds, strict=False):
            keep = name.lower() in computed or dialect is None
            values.append(value if keep else dialect.python_value(value, kind))  # type: ignore[union-attr]
        result.append((*values, *row[len(columns) :]))  # the computed columns come last
    return result


def _order(row: tuple[Any, ...]) -> tuple[tuple[bool, Any], ...]:
    return tuple((value is not None, value) for value in row)


def csv_text(result: OracleResult) -> str:
    """Return the rows as CSV with a header, in the text format of the legacy goldens."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(result.columns)
    writer.writerows([_text(value) for value in row] for row in result.rows)
    return out.getvalue()


def _text(value: Any) -> str:
    """Null is empty; a time stamp shows milliseconds only when it has them."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ", timespec="milliseconds" if value.microsecond else "seconds")
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)
