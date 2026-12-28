"""The numbers a report shows, computed on the reference engine (SPEC 40.2, conformance rule 1).

SQL only reads the datasets. Totals, pivots and ratios are added up here in Decimal, so a binding
that lets its tool add up is compared with another calculation than its own.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from harness.core.artifacts.reporting import Aggregated, ChartBlock, KpiBlock, PivotBlock
from harness.core.parity.hints import MASK
from harness.core.report.fields import block_fields
from harness.core.report.models import (
    BlockJob,
    Cells,
    Place,
    ReportJob,
    Results,
    Rows,
    Value,
    View,
)
from harness.core.workbook.recompute import PRECISION, key, number
from harness.errors import CheckFailedError

MAX_ROWS = 100_000

type Record = Mapping[str, Value]


def compute(job: ReportJob, query: Callable[[str], Any]) -> Results:
    """Run the datasets and work out every block. `query` runs a SELECT and returns a QueryResult.

    A parameter value that the report does not offer is refused.
    """
    datasets = {item.name: _rows(job, item.name, query(item.sql)) for item in job.datasets}
    for parameter in job.parameters:
        if parameter.options is None:
            continue
        dataset, column = parameter.options
        offered = {key_text(value) for value in datasets[dataset].column(column)}
        if key_text(parameter.value) not in offered:
            secret = parameter.name in job.hidden
            listed = ", ".join(sorted(offered)[-5:]) or "nothing"
            raise CheckFailedError(
                f"{job.id}: `{MASK if secret else parameter.value}` is no value of "
                f"`{parameter.name}`: `{dataset}` offers {MASK if secret else listed}."
            )
    views = {}
    for block in job.blocks:
        if block.spec.type == "text":
            views[block.path] = View(block.path, "text")
            continue
        rows = datasets[block.spec.dataset]
        if block.sql is not None:
            rows = _rows(job, block.path, query(block.sql))
        views[block.path] = view(block, rows)
    return Results(datasets, views)


def _rows(job: ReportJob, name: str, result: Any) -> Rows:
    if result.truncated:
        raise CheckFailedError(
            f"{job.id}: `{name}` has more than {MAX_ROWS} rows. A report shows fewer: add up or "
            "filter in the dataset."
        )
    for row in result.rows:
        for column, value in zip(result.columns, row, strict=True):
            if isinstance(value, float | Decimal) and not math.isfinite(value):
                raise CheckFailedError(
                    f"{job.id}: `{name}` gives {value} in `{column}`, which is no number for a "
                    "reader. Divide with `safe_divide` in the mart."
                )
    return Rows(tuple(result.columns), tuple(map(tuple, result.rows)))


def view(block: BlockJob, rows: Rows) -> View:
    """Lay out one block over its rows."""
    spec = block.spec
    if spec.type == "table":
        shown = tuple(spec.columns) or rows.columns
        cells: Cells = {}
        down = []
        for at, record in enumerate(rows.records(), 1):
            down.append((at,))
            for name in shown:
                cells[(row_place(at), name)] = record[name]
        return View(block.path, "table", fields=shown, down=tuple(down), cells=cells)
    records = rows.records()
    _, values = block_fields(block)
    fields = tuple(name for name, _ in values)
    if isinstance(spec, KpiBlock):
        cells = {((), name): aggregate(made, name, records, block.path) for name, made in values}
        return View(block.path, "kpi", fields=fields, cells=cells)
    if isinstance(spec, ChartBlock):
        series = (spec.series,) if spec.series else ()
        return _cross(block, values, records, (spec.x,), series, totals=(False, False))
    assert isinstance(spec, PivotBlock)  # noqa: S101 - the other types are handled above
    totals = (spec.totals.rows and bool(spec.columns), spec.totals.columns and bool(spec.rows))
    return _cross(block, values, records, tuple(spec.rows), tuple(spec.columns), totals=totals)


def row_place(number_of_row: int) -> Place:
    """Return the place of a table row: its number, from 1."""
    return (("#", str(number_of_row)),)


def place(names: Sequence[str], values: Sequence[Value]) -> Place:
    """Return the place of the given keys."""
    return tuple(sorted((n, key_text(v)) for n, v in zip(names, values, strict=True)))


def _cross(
    block: BlockJob,
    values: Sequence[tuple[str, Aggregated]],
    records: Sequence[Record],
    row_fields: tuple[str, ...],
    column_fields: tuple[str, ...],
    *,
    totals: tuple[bool, bool],
) -> View:
    """Add up every cell that has rows; `totals` adds one per row and one per column."""
    down = _members(block, records, row_fields)
    across = _members(block, records, column_fields)
    groups: dict[Place, list[Record]] = {}
    per_row, per_column = totals
    for record in records:
        rows = [record[name] for name in row_fields]
        columns = [record[name] for name in column_fields]
        both = (*row_fields, *column_fields)
        kept = [place(both, [*rows, *columns])]
        if per_row:
            kept.append(place(row_fields, rows))
        if per_column:
            kept.append(place(column_fields, columns))
        if per_row and per_column:
            kept.append(())
        for where in dict.fromkeys(kept):
            groups.setdefault(where, []).append(record)
    cells: Cells = {}
    for where, found in groups.items():
        for name, made in values:
            cells[(where, name)] = aggregate(made, name, found, block.path)
    return View(
        block.path,
        block.spec.type,
        fields=tuple(name for name, _ in values),
        row_fields=row_fields,
        column_fields=column_fields,
        down=down,
        across=across,
        cells=cells,
    )


def _members(
    block: BlockJob, records: Iterable[Record], names: Sequence[str]
) -> tuple[tuple[Value, ...], ...]:
    """Return the distinct keys in their natural order, nulls last."""
    found: dict[Place, tuple[Value, ...]] = {}
    for record in records:
        values = tuple(record[name] for name in names)
        known = found.setdefault(place(names, values), values)
        if [v is None for v in known] != [v is None for v in values]:
            raise CheckFailedError(
                f"`{block.path}`: a key is empty text in one row and null in another. The reader "
                "cannot tell them apart; give one of them a name in the dataset."
            )
    return tuple(sorted(found.values(), key=lambda row: [_sort(value) for value in row]))


def _sort(value: Value) -> tuple[int, Any]:
    if value is None:
        return (3, "")
    if isinstance(value, bool):
        return (0, int(value))
    if isinstance(value, int | float | Decimal):
        return (0, value)
    if isinstance(value, dt.date):
        return (1, key_text(value))
    return (2, str(value))


def aggregate(made: Aggregated, name: str, records: Sequence[Record], where: str) -> Value:
    """Return the shown number of a cell; no rows, or no divisor, give nothing."""
    kind = made.aggregation
    if kind == "ratio":
        top = _total(records, str(made.numerator), where)
        bottom = _total(records, str(made.denominator), where)
        return None if top is None or not bottom else top / bottom
    if kind == "sum":
        return _total(records, name, where)
    values = [record[name] for record in records]
    if kind == "none":
        if len(values) > 1:
            raise CheckFailedError(
                f"`{where}` shows `{name}` without an aggregation, and {len(values)} rows share "
                "one cell."
            )
        return values[0] if values else None
    there = [value for value in values if value is not None]
    if kind == "count":
        return len(there)
    if not there:
        return None
    if kind == "avg":
        total = _total(records, name, where)
        return None if total is None else total / len(there)
    return (max if kind == "max" else min)(there, key=_sort)


def _total(records: Sequence[Record], name: str, where: str) -> Decimal | None:
    numbers = []
    for record in records:
        value = record[name]
        if value is None:
            continue
        found = number(value)
        if found is None:
            raise CheckFailedError(f"`{where}` adds up `{name}`, and a value of it is no number.")
        numbers.append(found)
    return sum(numbers, Decimal(0)) if numbers else None


def key_text(value: Any) -> str:
    """Return a key as text. Excel keeps a date as a time at midnight, so both read the same."""
    if isinstance(value, Decimal):
        whole = value == value.to_integral_value()
        return str(int(value)) if whole else format(value.normalize(), "f")
    if isinstance(value, dt.datetime):
        value = value.replace(tzinfo=None)
    return key(value).removesuffix("T00:00:00")


def same(left: Value, right: Value) -> bool:
    """Tell whether two shown values are equal: numbers at the 15 digits that Excel keeps.

    One unit of the 15th digit is allowed, because two engines may add doubles in another order.
    """
    first, second = number(left), number(right)
    if first is None or second is None:
        return key_text(left) == key_text(right)
    if first == second or not (first.is_finite() and second.is_finite()):
        return first == second
    unit = Decimal(1).scaleb(max(first.adjusted(), second.adjusted()) - PRECISION + 1)
    return abs(first - second) <= unit
