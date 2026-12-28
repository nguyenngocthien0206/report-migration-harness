"""V14: report conformance with each report binding, and the old workbooks (SPEC 11, 40.2)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.migration import ReportParity
from harness.core.oracle import file_digest
from harness.core.parity.spec import resolve
from harness.core.project import Artifact, Project, files_of
from harness.core.registry import discover_bindings, is_installed, load
from harness.core.report.coverage import column_letters, source_file, split_address, uncovered
from harness.core.report.parity import (
    Address,
    Comparison,
    Tolerance,
    compare,
    pivot_cells,
    range_cells,
    report_cells,
)
from harness.core.report.run import Checked, Reports, check_all
from harness.core.verify.scope import EVIDENCE
from harness.core.verify.steps import StepResult
from harness.errors import CheckFailedError, ConfigError, InfrastructureError
from harness.interfaces import ExtractorContext, Finding, Severity

REPORT = "report-parity.md"
ENTRIES = TypeAdapter(list[ReportParity])
SHOWN = 5
HINT_DATA = (
    "Compare the filters, the parameters and the totals of the report with those of the workbook; "
    "then the mart (SPEC Appendix D)."
)
HINT_ENTRY = "Fix the entry in `report_parity`, or the block it names."
HINT_COVER = "Add an entry to `report_parity` for it."
HINT_SPEC = "Run `harness report test <report>` to see more."
HINT_TOOL = "Install LibreOffice (`soffice`); a `.xls` file is read through a converted copy."


def report_files(project: Project, manifest: Artifact) -> list[str]:
    """The report specs that the manifest lists."""
    return [path for path in files_of(manifest.data, "reports.*") if path in project.artifacts]


def report_step(
    project: Project, config: ProjectConfig, manifest: Artifact, reports: Reports
) -> StepResult:
    """Check the reports of the migration on what was built, and write `report-parity.md`."""
    step = StepResult("V14")
    ids = [str(project.artifacts[p].data.get("id")) for p in report_files(project, manifest)]
    if not ids:
        return step.skip("The manifest lists no report.")
    entries = _entries(manifest)
    where = f"{manifest.path}#report_parity"
    if strangers := sorted({item.report for item in entries} - set(ids)):
        message = f"`report_parity` names `{strangers[0]}`, which `reports` does not list."
        step.add(_finding("V14/entry", message, HINT_ENTRY, where))
        entries = [item for item in entries if item.report in ids]
    wanted: list[tuple[str, Mapping[str, Any] | None]] = [(name, None) for name in ids]
    wanted += [(item.report, item.parameters) for item in entries if item.parameters]
    work = project.root / "build" / "verify" / str(manifest.data.get("id")) / "report"

    def problem(name: str, message: str) -> None:
        location = project.by_id("report")[name].path
        step.add(_finding("V14/report", message, HINT_SPEC, location))

    checked = check_all(reports, wanted, _bindings(step, config), work, problem)
    for item in checked:
        step.extend(item.findings)
    old = _Workbooks(project, manifest, entries)
    for problem_found in old.problems():
        step.add(_finding("V14/coverage", f"{problem_found}.", HINT_COVER, where))
    results = [_compared(step, item, old, reports, manifest, project) for item in entries]
    step.artifacts.append(_write(project, manifest, checked, entries, results))
    return step


def _finding(
    rule: str, message: str, hint: str, where: str, severity: Severity = "error"
) -> Finding:
    return Finding(rule=rule, severity=severity, message=message, hint=hint, location=where)


def _entries(manifest: Artifact) -> list[ReportParity]:
    try:
        return ENTRIES.validate_python(manifest.data.get("report_parity") or [])
    except ValidationError as error:
        raise ConfigError(f"{manifest.path}: `report_parity` is not valid: {error}") from error


def _bindings(step: StepResult, config: ProjectConfig) -> list[str]:
    """The full report bindings of `harness.yaml`; two must be there (SPEC 11, D-036)."""
    infos = {info.name: info for info in discover_bindings("report")}
    found = []
    for name in dict.fromkeys(config.bindings.report.default):
        info = infos.get(name)
        if info is None or info.target_status != "full":
            continue
        if info.implemented and is_installed(info):
            found.append(name)
            continue
        message = f"`{name}` is not installed, so nothing was compared through it."
        hint = f"Install the extra `{info.extra}`."
        step.add(_finding("V14/binding", message, hint, "harness.yaml"))
    if len(found) < 2:
        message = f"V14 compares two report bindings, and {len(found)} can run."
        hint = "Name both full bindings, `excel` and `evidence`, in `bindings.report.default`."
        step.add(_finding("V14/binding", message, hint, "harness.yaml"))
    return found


class _Workbooks:
    """The old workbooks of a migration, read through the extractor."""

    def __init__(
        self, project: Project, manifest: Artifact, entries: Sequence[ReportParity]
    ) -> None:
        self.root = project.root
        self.entries = entries
        listed = (manifest.data.get("legacy") or {}).get("workbooks") or []
        paths = [f"{manifest.folder}/{path}" for path in listed]
        self.bundles = [project.artifacts[p].data for p in paths if p in project.artifacts]
        self.reader = load("extractors", "excel_workbook")(ExtractorContext(project.root))

    def problems(self) -> list[str]:
        """What no entry compares, and files that are not the extracted ones."""
        found = []
        for bundle in self.bundles:
            path, digest = source_file(bundle)
            file = self.root / path
            if not file.is_file() or file_digest(file) != digest:
                found.append(f"`{path}` is not the workbook that was extracted")
                continue
            found += list(uncovered(bundle, self.entries, self._header))
        known = {source_file(bundle)[0] for bundle in self.bundles}
        found += [
            f"`{entry.name}` compares `{entry.workbook}`, which is no workbook of the migration"
            for entry in self.entries
            if entry.workbook not in known
        ]
        return found

    def _header(self, entry: ReportParity) -> dict[int, str]:
        """The names in the first row of a range, by the number of their column."""
        _, area = split_address(entry.range.area) if entry.range else (None, None)
        if entry.range is None or area is None:
            return {}
        try:
            rows = self.reader.values(entry.workbook, entry.range.sheet, entry.range.area)
        except (CheckFailedError, InfrastructureError):
            return {}  # the comparison of the entry says so
        return {at: str(name) for at, name in enumerate(rows[0], area[0]) if name is not None}

    def cells(self, entry: ReportParity, hidden: frozenset[str]) -> dict[Address, Any]:
        """The saved values of an entry."""
        if entry.pivot is not None:
            shown = self.reader.pivot_values(entry.workbook, entry.pivot, entry.sheet)
            return pivot_cells(entry, shown, hidden)
        assert entry.range is not None  # noqa: S101 - the model asks for one of both
        rows = self.reader.values(entry.workbook, entry.range.sheet, entry.range.area)
        found = range_cells(entry, rows, hidden)
        used = self._used(entry)
        self._check_columns(entry, used)
        self._check_end(entry, [str(name) for name in rows[0]], used)
        return found

    def _used(self, entry: ReportParity) -> tuple[int, int, int, int]:
        """The first column and row and the last ones of the sheet of a range."""
        assert entry.range is not None  # noqa: S101 - `cells` checked it
        areas = [
            split_address(text)[1]
            for text in (
                entry.range.area,
                *(
                    str(item.get("used_range"))
                    for bundle in self.bundles
                    if source_file(bundle)[0] == entry.workbook
                    for item in bundle.get("sheets") or []
                    if item.get("name") == entry.range.sheet
                ),
            )
        ]
        left, top, right, bottom = zip(*(area for area in areas if area), strict=True)
        return min(left), min(top), max(right), max(bottom)

    def _check_columns(self, entry: ReportParity, used: tuple[int, int, int, int]) -> None:
        """Refuse a named column of the sheet that nobody compares and nobody explains."""
        assert entry.range is not None  # noqa: S101 - `cells` checked it
        sheet, (_, area) = entry.range.sheet, split_address(entry.range.area)
        assert area is not None  # noqa: S101 - the model checks the form
        whole = f"{column_letters(used[0])}{area[1]}:{column_letters(used[2])}{area[1]}"
        (row,) = self.reader.values(entry.workbook, sheet, whole)
        names = [str(name) for name in row if name not in (None, "")]
        others = {
            name
            for item in self.entries
            if item.range and item.workbook == entry.workbook and item.range.sheet == sheet
            for name in (*item.keys, *item.values)
        }
        if unknown := sorted(set(entry.omitted) - set(names)):
            raise CheckFailedError(
                f"`report_parity` `{entry.name}`: `omitted` names `{unknown[0]}`, which is no "
                f"column of `{sheet}`."
            )
        if left := [name for name in names if name not in others and name not in entry.omitted]:
            raise CheckFailedError(
                f"`report_parity` `{entry.name}`: nobody compares the column `{left[0]}` of "
                f"`{sheet}`. Compare it, or give the reason in `omitted`."
            )

    def _check_end(
        self, entry: ReportParity, header: Sequence[str], used: tuple[int, int, int, int]
    ) -> None:
        """Refuse a range that stops above more values, unless another entry compares those."""
        assert entry.range is not None  # noqa: S101 - `cells` checked it
        sheet = entry.range.sheet
        _, area = split_address(entry.range.area)
        if area is None or used[3] <= area[3]:
            return
        left, right = re.findall("[A-Z]+", entry.range.area)
        first, last = area[3] + 1, used[3]
        others = [
            split_address(item.range.area)[1]
            for item in self.entries
            if item.range and item.workbook == entry.workbook and item.range.sheet == sheet
        ]
        rows = self.reader.values(entry.workbook, sheet, f"{left}{first}:{right}{last}")
        for number, row in enumerate(rows, first):
            if any(other and other[1] <= number <= other[3] for other in others):
                continue
            if any(
                value not in (None, "")
                for name, value in zip(header, row, strict=True)
                if name in entry.values
            ):
                raise CheckFailedError(
                    f"`report_parity` `{entry.name}`: the range ends at row {area[3]}, and row "
                    f"{number} of `{sheet}` has values too. Compare them as well."
                )


def _compared(
    step: StepResult,
    entry: ReportParity,
    old: _Workbooks,
    reports: Reports,
    manifest: Artifact,
    project: Project,
) -> Comparison | None:
    """Compare one entry; its problems are errors, its differences follow `gating`."""
    where = f"{manifest.path}#report_parity.{entry.name}"
    if not (project.root / entry.workbook).is_file():
        return None  # the coverage says so
    try:
        job, results = reports.get(entry.report, entry.parameters)
        cells = old.cells(entry, job.hidden)
        view = results.views.get(entry.block)
        if view is None or view.type in ("text", "kpi"):
            known = ", ".join(b.path for b in job.blocks if b.spec.type not in ("text", "kpi"))
            raise CheckFailedError(
                f"`report_parity` `{entry.name}`: `{entry.block}` is no table, pivot or chart of "
                f"{entry.report}. Known: {known}."
            )
        new = report_cells(entry, view, job.hidden)
        result = compare(entry, cells, new, _tolerances(project, manifest))
        result.differences = [item.masked(job.hidden) for item in result.differences]
    except InfrastructureError as error:
        message = f"`{entry.name}`: the workbook cannot be read here: {error}"
        step.add(_finding("V14/workbook", message, HINT_TOOL, where))
        return None
    except (CheckFailedError, ConfigError) as error:
        step.add(_finding("V14/entry", str(error), HINT_ENTRY, where))
        return None
    result.notes += [f"`{name}` is not compared: {why}" for name, why in entry.omitted.items()]
    if not result.compared:
        message = f"`{entry.name}` compares nothing."
        step.add(_finding("V14/entry", message, HINT_ENTRY, where))
    if result.differences:
        listed = "; ".join(map(str, result.differences[:SHOWN]))
        more = len(result.differences) - SHOWN
        message = (
            f"`{entry.name}`: {len(result.differences)} of {result.compared} numbers differ from "
            f"`{entry.workbook}`: {listed}{f'; and {more} more' if more > 0 else ''}."
        )
        severity: Severity = "error" if entry.gating else "warning"
        step.add(_finding("V14/workbook", message, HINT_DATA, where, severity))
    return result


def _tolerances(project: Project, manifest: Artifact) -> dict[str, Tolerance]:
    """The tolerances of the signed parity spec, by target column. No other one is allowed."""
    if manifest.data.get("parity") is None:
        return {}
    return {
        rule.column: (Decimal(str(rule.abs_tolerance)), Decimal(str(rule.rel_tolerance)))
        for rule in resolve(project, manifest).measures.values()
    }


def _write(
    project: Project,
    manifest: Artifact,
    checked: Sequence[Checked],
    entries: Sequence[ReportParity],
    results: Sequence[Comparison | None],
) -> str:
    lines = [
        "<!-- generated by harness verify; do not edit -->",
        f"# Report parity of {manifest.data.get('id')}",
        "",
        "## Reports",
        "",
        "| Report | Binding | Result |",
        "| --- | --- | --- |",
    ]
    outcome: dict[tuple[str, str], int] = {}
    for item in checked:
        name = (item.report, item.binding)
        outcome[name] = outcome.get(name, 0) + len(item.findings)
    for (report, binding), count in sorted(outcome.items()):
        text = "equals the computed numbers" if not count else f"{count} findings"
        lines.append(f"| `{report}` | `{binding}` | {text} |")
    lines += [
        "",
        "## Old workbooks",
        "",
        "| Entry | Workbook | Place | Block | Numbers | Different | Gating |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    notes = []
    for entry, result in zip(entries, results, strict=True):
        place = entry.pivot or (f"{entry.range.sheet}!{entry.range.area}" if entry.range else "")
        counts = "not compared | |" if result is None else f"{result.compared} | {_count(result)} |"
        lines.append(
            f"| `{entry.name}` | `{Path(entry.workbook).name}` | `{place}` | `{entry.block}` | "
            f"{counts} {'yes' if entry.gating else 'no'} |"
        )
        notes += [f"- `{entry.name}`: {note}" for note in (result.notes if result else [])]
        if not entry.gating:
            notes.append(f"- `{entry.name}` does not gate: {entry.reason}")
        if result and result.differences:
            notes += [f"- `{entry.name}`: {item}" for item in result.differences]
    if notes:
        lines += ["", *notes]
    folder = project.root / manifest.folder / EVIDENCE
    folder.mkdir(parents=True, exist_ok=True)
    (folder / REPORT).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f"{EVIDENCE}/{REPORT}"


def _count(result: Comparison) -> int:
    return len(result.differences)
