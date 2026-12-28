"""Compares the output of a report binding with the job and the computed numbers (SPEC 40.2)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from harness.core.report.compute import key_text, same
from harness.core.report.models import (
    LANGUAGES,
    BlockJob,
    Cells,
    ReportJob,
    Results,
)
from harness.interfaces import Finding, ReportOutput, ShownBlock

VALUES = "report/values"
STRUCTURE = "report/structure"
SHOWN = 5  # differences named in one finding


def check_outputs(
    job: ReportJob, results: Results, outputs: Sequence[ReportOutput], binding: str
) -> list[Finding]:
    """Return what differs, for every language."""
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
    return found


def _finding(rule: str, job: ReportJob, message: str) -> Finding:
    return Finding(
        rule=rule,
        severity="error",
        message=message,
        hint="The binding shows something else than the spec says. Fix the binding, not the spec.",
        location=job.id,
    )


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
                yield f"the parameter `{name}` is `{output.parameters[name]}`, not `{value}`."
    wanted = [(block.path, block.spec.type) for block in job.blocks]
    shown = [(f"{block.page}/{block.name}", block.type) for block in output.blocks]
    if shown != wanted:
        yield f"the blocks are {shown}, not {wanted}."


def _values(job: ReportJob, results: Results, output: ReportOutput) -> Iterator[str]:
    shown = {f"{block.page}/{block.name}": block for block in output.blocks}
    for block in job.blocks:
        found = shown.get(block.path)
        if found is None:
            continue  # the structure says so
        if block.spec.type == "text":
            yield from _text(block, found, output.language)
            continue
        problems = differences(results.views[block.path].cells, found.cells)
        if problems:
            listed = "; ".join(problems[:SHOWN])
            more = f"; and {len(problems) - SHOWN} more" if len(problems) > SHOWN else ""
            yield f"`{block.path}` differs in {len(problems)} cells: {listed}{more}."


def _text(block: BlockJob, found: ShownBlock, language: str) -> Iterator[str]:
    wanted = str(getattr(block.spec, f"text_{language}"))
    if found.text.split() != wanted.split():
        yield f"`{block.path}` reads `{found.text}`."


def differences(expected: Cells, shown: Mapping[Any, Any]) -> list[str]:
    """Return every cell that differs. A cell without a value and a missing cell are the same."""
    found = []
    for address in sorted({*expected, *shown}):
        left, right = expected.get(address), shown.get(address)
        if not same(left, right):
            found.append(f"{cell_name(address)} is {_shown(right)}, not {_shown(left)}")
    return found


def cell_name(address: tuple[tuple[tuple[str, str], ...], str]) -> str:
    """Return a cell address as text: `net_revenue [region=HN]`."""
    place, name = address
    keys = ", ".join(f"{key}={value}" for key, value in place)
    return f"{name} [{keys or 'total'}]"


def _shown(value: Any) -> str:
    return "empty" if value is None else key_text(value)
