"""Checks that the blocks, the formats and the parameters of a report name what is there."""

from __future__ import annotations

import re
from collections.abc import Iterator

from harness.core.artifacts.reporting import (
    Aggregated,
    ChartBlock,
    KpiBlock,
    PivotBlock,
    ReportSpec,
    TableBlock,
)
from harness.core.report.models import BlockJob, ReportJob
from harness.errors import ConfigError


def check_names(spec: ReportSpec) -> None:
    """Refuse two pages, datasets or parameters of one name: the second would hide the first."""
    for what, items in (
        ("pages", spec.pages),
        ("datasets", spec.datasets),
        ("parameters", spec.parameters),
    ):
        names = [item.name for item in items]
        if doubled := sorted({name for name in names if names.count(name) > 1}):
            raise ConfigError(f"{spec.id}: two {what} are named `{doubled[0]}`.")


def check_fields(job: ReportJob) -> None:
    """Refuse a report whose names do not fit together."""
    for page in job.pages:
        names = [block.name for block in page.blocks]
        if doubled := sorted({name for name in names if names.count(name) > 1}):
            raise ConfigError(f"{job.id}: two blocks of `{page.name}` are named `{doubled[0]}`.")
    shown: set[str] = set()
    for block in job.blocks:
        shown |= set(_block(job, block))
    known = shown | {column.name for data in job.datasets for column in data.columns}
    formats = job.formatting
    conditional = [item.column for item in formats.conditional]
    for name in [*formats.labels, *formats.numbers, *formats.units, *conditional]:
        if name not in known and name not in {item.name for item in job.parameters}:
            raise ConfigError(f"{job.id}: `formatting` names `{name}`, which nothing shows.")
    for parameter in job.parameters:
        if parameter.options is None:
            continue
        dataset, column = parameter.options
        found = next((item for item in job.datasets if item.name == dataset), None)
        if found is None or column not in {item.name for item in found.columns}:
            raise ConfigError(
                f"{job.id}: `allowed_values_from` of `{parameter.name}` is "
                f"`<dataset>.<column>`, and `{dataset}.{column}` is none (Q-132)."
            )
        if re.search(rf":{parameter.name}\b", found.query):
            raise ConfigError(
                f"{job.id}: `{dataset}` gives the values of `{parameter.name}`, so it cannot "
                "be filtered by it."
            )


def block_fields(block: BlockJob) -> tuple[list[str], list[tuple[str, Aggregated]]]:
    """Return the key columns of a block, and its numbers with how they are made."""
    spec = block.spec
    if isinstance(spec, KpiBlock):
        return [], [(spec.value, spec)]
    if isinstance(spec, PivotBlock):
        return [*spec.rows, *spec.columns], [(item.field, item) for item in spec.values]
    if isinstance(spec, ChartBlock):
        return [spec.x, *([spec.series] if spec.series else [])], [(spec.y, spec)]
    return [], []


def hidden_names(job: ReportJob, masked: set[str]) -> frozenset[str]:
    """Return `masked` with the ratios and the parameters that show the same values."""
    found = set(masked)
    for block in job.blocks:
        for name, made in block_fields(block)[1]:
            if made.aggregation == "ratio" and {made.numerator, made.denominator} & masked:
                found.add(name)
    found |= {item.name for item in job.parameters if item.options and item.options[1] in masked}
    return frozenset(found)


def _block(job: ReportJob, block: BlockJob) -> Iterator[str]:
    """Yield the names a block shows, after checking them."""
    spec = block.spec
    if spec.type == "text":
        return
    data = next((item for item in job.datasets if item.name == spec.dataset), None)
    if data is None:
        raise ConfigError(f"{job.id}: `{block.path}` reads `{spec.dataset}`, which is no dataset.")
    columns = [column.name for column in data.columns]
    keys, values = block_fields(block)
    if isinstance(spec, TableBlock):
        keys = list(spec.columns)
    needed = list(keys)
    for name, made in values:
        if made.aggregation == "ratio":
            needed += [str(made.numerator), str(made.denominator)]
            if name in columns:
                raise ConfigError(
                    f"{job.id}: the ratio `{name}` of `{block.path}` has the name of a column of "
                    f"`{data.name}`. Give it a name of its own."
                )
        else:
            needed.append(name)
    if unknown := [name for name in needed if name not in columns]:
        raise ConfigError(
            f"{job.id}: `{block.path}` shows `{unknown[0]}`, which `{data.name}` does not select."
        )
    names = [*keys, *(name for name, _ in values)]
    if doubled := sorted({name for name in names if names.count(name) > 1}):
        raise ConfigError(f"{job.id}: `{block.path}` shows `{doubled[0]}` twice.")
    if isinstance(spec, PivotBlock) and not keys:
        raise ConfigError(f"{job.id}: `{block.path}` has no `rows` and no `columns`; use a kpi.")
    yield from names or columns
