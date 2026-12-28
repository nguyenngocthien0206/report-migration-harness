"""Compares the output of a report binding with the job and the computed numbers (SPEC 40.2)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence, Set
from typing import Any

from harness.core.artifacts.reporting import ChartBlock, KpiBlock
from harness.core.parity.hints import MASK
from harness.core.report.compute import key_text, same
from harness.core.report.models import (
    LANGUAGES,
    BlockJob,
    Cells,
    ReportJob,
    Results,
)
from harness.interfaces import Finding, ReportOutput, Severity, ShownBlock, ShownData

VALUES = "report/values"
STRUCTURE = "report/structure"
MISSING = "report/missing"
HINT = "The binding shows something else than the spec says. Fix the binding, not the spec."
HINT_MISSING = "The report says so in the place of the block. Show it with another binding."
SHOWN = 5  # differences named in one finding


def check_outputs(
    job: ReportJob,
    results: Results,
    outputs: Sequence[ReportOutput],
    binding: str,
    *,
    partial: bool = False,
) -> list[Finding]:
    """Return what differs, for every language.

    A block that the binding says it cannot show is an error too. With `partial`, for a binding that
    only renders, it is a warning.
    """
    found: list[Finding] = []
    given = [output.language for output in outputs]
    if sorted(given) != sorted(LANGUAGES):
        message = f"{job.id} through `{binding}` is there in {given}, not once in each language."
        found.append(_finding(STRUCTURE, job, message))
    for output in outputs:
        where = f"{job.id} through `{binding}` ({output.language})"
        found += [_finding(STRUCTURE, job, f"{where}: {text}") for text in _structure(job, output)]
        found += [
            _finding(VALUES, job, f"{where}: {text}") for text in _values(job, results, output)
        ]
        severity: Severity = "warning" if partial else "error"
        found += [
            _finding(MISSING, job, f"{where}: {text}", HINT_MISSING, severity)
            for text in _missing(output)
        ]
    return found


def _finding(
    rule: str, job: ReportJob, message: str, hint: str = HINT, severity: Severity = "error"
) -> Finding:
    return Finding(
        rule=rule,
        severity=severity,
        message=message,
        hint=hint,
        location=job.id,
    )


def _missing(output: ReportOutput) -> Iterator[str]:
    for block in output.blocks:
        if block.missing:
            yield f"`{block.page}/{block.name}` is not shown: {block.missing}"


def _structure(job: ReportJob, output: ReportOutput) -> Iterator[str]:
    if output.title != job.titles.get(output.language):
        yield f"the title is `{output.title}`."
    pages = tuple(page.name for page in job.pages)
    if output.pages != pages:
        yield f"the pages are {list(output.pages)}, not {list(pages)}."
    expected = {item.name: item.value for item in job.parameters}
    if set(output.parameters) != set(expected):
        yield f"the parameters are {sorted(output.parameters)}, not {sorted(expected)}."
    else:
        for name, value in expected.items():
            if key_text(output.parameters[name]) != key_text(value):
                given = f"`{output.parameters[name]}`, not `{value}`"
                yield f"the parameter `{name}` is {MASK if name in job.hidden else given}."
    wanted = [(block.path, block.spec.type) for block in job.blocks]
    shown = [(f"{block.page}/{block.name}", block.type) for block in output.blocks]
    if shown != wanted:
        yield f"the blocks are {shown}, not {wanted}."


def _values(job: ReportJob, results: Results, output: ReportOutput) -> Iterator[str]:
    shown = {f"{block.page}/{block.name}": block for block in output.blocks}
    for block in job.blocks:
        found = shown.get(block.path)
        if found is None or found.missing:
            continue  # the structure or `_missing` says so
        if block.spec.type == "text":
            yield from _text(block, found, output.language)
            continue
        cells = results.views[block.path].cells
        yield from _listed(f"`{block.path}`", differences(cells, found.cells, job.hidden))
        yield from _labels(job, block, results, found, output.language)
    if output.datasets is not None:
        yield from _datasets(job, results, output.datasets, output.language)


def _listed(what: str, problems: Sequence[str]) -> Iterator[str]:
    if problems:
        more = f"; and {len(problems) - SHOWN} more" if len(problems) > SHOWN else ""
        yield f"{what} differs in {len(problems)} cells: {'; '.join(problems[:SHOWN])}{more}."


def _labels(
    job: ReportJob, block: BlockJob, results: Results, found: ShownBlock, language: str
) -> Iterator[str]:
    """Compare the titles of the fields. A block without a number may leave them out."""
    view, spec = results.views[block.path], block.spec
    names = [*view.row_fields, *view.column_fields, *view.fields]
    wanted = {name: job.label(name, language) for name in names}
    needed = set(names)
    if not view.row_fields:
        needed -= set(view.column_fields)  # a cross table without rows has no place for them
    if isinstance(spec, KpiBlock):
        wanted = {spec.value: job.kpi_label(spec, language)}
    elif isinstance(spec, ChartBlock):
        needed = {spec.y} if spec.chart == "pie" else {spec.x, spec.y}
    if view.cells and (missing := sorted(needed - set(found.labels))):
        yield f"`{block.path}` shows no title for `{missing[0]}`."
    for name, text in sorted(found.labels.items()):
        if text != wanted.get(name):
            yield f"`{block.path}` calls `{name}` `{text}`, not `{wanted.get(name)}`."


def _datasets(
    job: ReportJob, results: Results, shown: Mapping[str, ShownData], language: str
) -> Iterator[str]:
    """Compare the data that people can filter, row by row."""
    if set(shown) != set(results.datasets):
        yield f"the data is that of {sorted(shown)}, not {sorted(results.datasets)}."
    for name, rows in results.datasets.items():
        found = shown.get(name)
        if found is None:
            continue
        labels = [(job.label(column, language), column) for column in rows.columns]
        titles = [(text, f"{text} [{column}]") for text, column in labels]
        if len(found.titles) != len(titles) or any(
            text not in allowed for text, allowed in zip(found.titles, titles, strict=True)
        ):
            yield f"the columns of `{name}` are {list(found.titles)}, not {[t for t, _ in labels]}."
            continue
        if len(found.rows) != len(rows.rows):
            yield f"`{name}` has {len(found.rows)} rows, not {len(rows.rows)}."
            continue
        problems = [
            f"{column} [row={at}] is {_shown(new, column, job.hidden)}, "
            f"not {_shown(old, column, job.hidden)}"
            for at, (left, right) in enumerate(zip(rows.rows, found.rows, strict=True), 1)
            for column, old, new in zip(rows.columns, left, right, strict=True)
            if not same(old, new)
        ]
        yield from _listed(f"the data `{name}`", problems)


def _text(block: BlockJob, found: ShownBlock, language: str) -> Iterator[str]:
    wanted = str(getattr(block.spec, f"text_{language}"))
    if found.text.split() != wanted.split():
        yield f"`{block.path}` reads `{found.text}`."


def differences(
    expected: Cells, shown: Mapping[Any, Any], hidden: Set[str] = frozenset()
) -> list[str]:
    """Return every cell that differs. A cell without a value and a missing cell are the same."""
    found = []
    for address in sorted({*expected, *shown}):
        left, right = expected.get(address), shown.get(address)
        if not same(left, right):
            new, old = (_shown(value, address[1], hidden) for value in (right, left))
            found.append(f"{cell_name(address, hidden)} is {new}, not {old}")
    return found


def cell_name(
    address: tuple[tuple[tuple[str, str], ...], str], hidden: Set[str] = frozenset()
) -> str:
    """Return a cell address as text: `net_revenue [region=HN]`. Hidden keys are masked."""
    place, name = address
    keys = ", ".join(f"{key}={MASK if key in hidden else value}" for key, value in place)
    return f"{name} [{keys or 'total'}]"


def _shown(value: Any, name: str, hidden: Set[str]) -> str:
    if name in hidden:
        return MASK
    return "empty" if value is None else key_text(value)
