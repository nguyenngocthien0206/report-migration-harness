"""The queries of a page: DuckDB SQL that Evidence runs in the browser and while it builds.

Every query reads the copy of the ports that `evidence sources` made, and the inputs of the page.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from harness.core.artifacts.reporting import (
    Aggregated,
    ChartBlock,
    KpiBlock,
    PivotBlock,
    TextBlock,
)
from harness.core.report.fields import block_fields
from harness.core.report.models import BlockJob, DatasetJob, ParameterJob, ReportJob

SOURCE = "ports"
MARK = re.compile(r"'__param_([a-z][a-z0-9_]*)__'")
NUMBERS = {"integer": "bigint", "number": "double", "boolean": "boolean"}
ROW_TOTAL, COLUMN_TOTAL = "total_of_rows", "total_of_columns"

type Kinds = Mapping[str, str | None]


def quoted(name: str) -> str:
    """Return a column name in quotes."""
    return '"' + name.replace('"', '""') + '"'


def dataset_name(name: str) -> str:
    """Return the name of the query of a dataset."""
    return f"data_{name}"


def block_name(name: str) -> str:
    """Return the name of the query of a block."""
    return f"block_{name}"


def option_name(parameter: str) -> str:
    """Return the name of the query with the values of an input."""
    return f"options_{parameter}"


def input_text(parameter: ParameterJob) -> str:
    """Return how SQL reads an input: a list gives `.value`, a text field gives itself."""
    tail = ".value" if parameter.options else ""
    return f"${{inputs.{parameter.name}{tail}}}"


def bound(template: str, parameters: Sequence[ParameterJob]) -> str:
    """Put the inputs of the page into a template."""
    known = {item.name: item for item in parameters}

    def swap(found: re.Match[str]) -> str:
        parameter = known[found[1]]
        text = f"'{input_text(parameter)}'"
        kind = NUMBERS.get(parameter.type)
        return f"cast({text} as {kind})" if kind else text

    return MARK.sub(swap, template)


def option_query(job: ReportJob, parameter: ParameterJob) -> str:
    """Return the query with the values of a list, as text."""
    dataset, column = parameter.options or ("", "")
    text = _as_text(column, _kinds(job.dataset(dataset)))
    return (
        f"select distinct {text} as value\nfrom ${{{dataset_name(dataset)}}}\norder by value desc"
    )


def _kinds(data: DatasetJob) -> Kinds:
    return {column.name: column.kind for column in data.columns}


def _as_text(name: str, kinds: Kinds) -> str:
    """Return a key as the text the reader sees: a date without its midnight."""
    if kinds.get(name) == "date":
        return f"strftime({quoted(name)}, '%Y-%m-%d')"
    if kinds.get(name) == "integer":  # Evidence holds every number as a double
        return f"cast(cast({quoted(name)} as bigint) as varchar)"
    return f"cast({quoted(name)} as varchar)"


def block_query(job: ReportJob, block: BlockJob) -> str:
    """Return the query of a block over the query of its dataset."""
    spec = block.spec
    if isinstance(spec, TextBlock):
        return ""
    data = job.dataset(spec.dataset)
    source = f"${{{dataset_name(spec.dataset)}}}"
    if block.template is not None:
        source = f"(\n{bound(block.template, job.parameters)}\n) as kept"
    _, values = block_fields(block)
    numbers = {name: f"{_aggregate(made, name)} as {quoted(name)}" for name, made in values}
    if isinstance(spec, KpiBlock):
        return f"select {', '.join(numbers.values())}\nfrom {source}"
    if isinstance(spec, ChartBlock):
        return _grouped(source, spec, list(numbers.values()), _kinds(data))
    if isinstance(spec, PivotBlock):
        return _crossed(source, spec, numbers, _kinds(data))
    names = spec.columns or [column.name for column in data.columns]
    return f"select {', '.join(map(quoted, names))}\nfrom {source}"


def _grouped(source: str, spec: ChartBlock, numbers: Sequence[str], kinds: Kinds) -> str:
    """Return a row per point. An axis of dates shows them as text, in their order."""
    keys = [spec.x, *([spec.series] if spec.series else [])]
    plain = {name for name in keys if kinds.get(name) in ("integer", "number")}
    shown = [
        f"{quoted(key) if key in plain else _as_text(key, kinds)} as {quoted(key)}" for key in keys
    ]
    places = ", ".join(str(at) for at in range(1, len(keys) + 1))
    return (
        f"select {', '.join([*shown, *numbers])}\nfrom {source}\n"
        f"group by {places}\norder by {places}"
    )


def _crossed(source: str, spec: PivotBlock, numbers: Mapping[str, str], kinds: Kinds) -> str:
    """Return a row per cell of a cross table, with its totals marked."""
    keys = [*spec.rows, *spec.columns]
    per_row = spec.totals.rows and bool(spec.columns)
    per_column = spec.totals.columns and bool(spec.rows)
    sets: list[Sequence[str]] = [keys]
    sets += [spec.rows] if per_row else []
    sets += [spec.columns] if per_column else []
    # Without columns the total of the columns is the grand total already.
    sets += [[]] if per_row and per_column else []
    listed = ", ".join(f"({', '.join(map(quoted, item))})" for item in sets)
    inner = [*map(quoted, keys), f"{_flag(spec.columns)} as {ROW_TOTAL}"]
    inner += [f"{_flag(spec.rows)} as {COLUMN_TOTAL}", *numbers.values()]
    outer = [f"{_as_text(key, kinds)} as {quoted(key)}" for key in keys]
    outer += [ROW_TOTAL, COLUMN_TOTAL, *map(quoted, numbers)]
    order = [COLUMN_TOTAL, ROW_TOTAL, *(f"cells.{quoted(key)} nulls last" for key in keys)]
    return (
        f"select {', '.join(outer)}\nfrom (\n  select {', '.join(inner)}\n  from {source}\n"  # noqa: S608
        f"  group by grouping sets ({listed})\n) as cells\norder by {', '.join(order)}"
    )


def _flag(fields: Sequence[str]) -> str:
    return f"grouping({quoted(fields[0])})" if fields else "0"


def _aggregate(made: Aggregated, name: str) -> str:
    """Return the aggregation of a cell. A ratio is one of sums, so its total is right too."""
    if made.aggregation == "ratio":
        top, bottom = quoted(str(made.numerator)), quoted(str(made.denominator))
        return f"sum({top}) / nullif(sum({bottom}), 0)"
    if made.aggregation == "none":
        return f"max({quoted(name)})"  # the render checked that a cell has one row
    return f"{made.aggregation}({quoted(name)})"
