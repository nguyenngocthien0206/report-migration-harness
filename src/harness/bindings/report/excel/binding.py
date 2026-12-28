"""Writes a report as two workbooks, one per language, and reads them back (SPEC 40.2).

The numbers are those that the core computed: a workbook has no formula and no macro. Next to the
workbooks, `layout.json` says where each block stands; people do not need it, `read` does.
"""

from __future__ import annotations

import datetime as dt
import json
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from harness.bindings.report.excel.blocks import PageWriter, Placed
from harness.bindings.report.excel.charts import HEIGHT_ROWS, chart, chart_data
from harness.bindings.report.excel.package import MOMENT, content
from harness.bindings.report.excel.readback import read_output
from harness.bindings.report.excel.style import (
    HEADING,
    LEFT,
    MUTED,
    TITLE,
    WORDS,
    fit,
    head,
    put,
    sheet_name,
)
from harness.core.artifacts.reporting import ChartBlock, KpiBlock, PivotBlock, TextBlock
from harness.core.report.models import LANGUAGES, BlockJob, ReportJob, Results, Rows
from harness.core.writing import write_bytes, write_text
from harness.errors import CheckFailedError
from harness.interfaces import (
    Artifact,
    ExecContext,
    Finding,
    Profile,
    RenderResult,
    ReportOutput,
    SupportReport,
)

LAYOUT = "layout.json"
MACROS = "vbaProject.bin"
MAX_ROWS, MAX_COLUMNS = 1_048_576, 16_384


class ExcelBinding:
    """Reports as `.xlsx` files."""

    name = "excel"
    layer = "report"
    version = "0.1.0"

    def supports(self, artifact: Artifact, profile: Profile) -> SupportReport:
        """Refuse only what does not fit on a sheet."""
        results: Results = artifact["results"]
        problems = {}
        for path, view in results.views.items():
            columns = len(view.row_fields) + (len(view.across) + 1) * max(len(view.fields), 1)
            if columns > MAX_COLUMNS or len(view.down) + 100 > MAX_ROWS:
                problems[path] = "it is larger than a sheet of Excel"
        return SupportReport(not problems, problems)

    def render(self, artifact: Artifact, profile: Profile, out: Path) -> RenderResult:
        """Write `<slug>.<language>.xlsx` for each language, and the layout."""
        job: ReportJob = artifact["job"]
        results: Results = artifact["results"]
        layout: dict[str, Any] = {}
        files = []
        for language in LANGUAGES:
            file = f"{job.slug}.{language}.xlsx"
            book, layout[file] = _workbook(job, results, language)
            write_bytes(out / file, content(book))
            files.append(Path(file))
        text = json.dumps(layout, ensure_ascii=False, indent=2, sort_keys=True)
        write_text(out / LAYOUT, text + "\n")
        return RenderResult((*files, Path(LAYOUT)))

    def validate(self, out: Path) -> list[Finding]:
        """Check that the files open, hold no macro and no formula."""
        found = []
        for path in sorted(out.glob("*.xls*")):
            try:
                with zipfile.ZipFile(path) as archive:
                    macros = any(name.endswith(MACROS) for name in archive.namelist())
                book = load_workbook(path)
            except Exception as error:  # openpyxl raises many kinds of error on a damaged part
                found.append(_finding(path, f"it cannot be opened: {error}"))
                continue
            if macros:
                found.append(_finding(path, "it holds a macro"))
            formulas = [
                f"{sheet.title}!{cell.coordinate}"
                for sheet in book.worksheets
                for row in sheet.iter_rows()
                for cell in row
                if cell.data_type == "f"
            ]
            if formulas:
                found.append(_finding(path, f"it holds a formula in {formulas[0]}"))
        if not found and not (out / LAYOUT).is_file():
            found.append(_finding(out / LAYOUT, "it is missing"))
        return found

    def read(
        self, out: Path, ctx: ExecContext, parameters: Mapping[str, Any]
    ) -> Sequence[ReportOutput]:
        """Read the shown values from the cells and the charts of each workbook."""
        file = out / LAYOUT
        if not file.is_file():
            raise CheckFailedError(f"{file.name} is missing. Render the report again.")
        layout = json.loads(file.read_text("utf-8"))
        return [read_output(out / name, layout[name]) for name in sorted(layout)]


def _finding(path: Path, problem: str) -> Finding:
    return Finding(
        rule="report/excel",
        severity="error",
        message=f"{path.name}: {problem}",
        hint="Render the report again.",
        location=path.name,
    )


def _workbook(job: ReportJob, results: Results, language: str) -> tuple[Workbook, Placed]:
    book = Workbook()
    book.remove(book.active)  # type: ignore[arg-type]
    book.properties.title = job.titles[language]
    book.properties.creator = job.owner
    book.properties.created = MOMENT
    book.properties.language = language
    words = WORDS[language]
    pages: list[Placed] = []
    sheets = []
    for page in job.pages:
        name = sheet_name(page.titles[language], book.sheetnames)
        sheets.append((page, book.create_sheet(name)))
    charts: Worksheet | None = None
    next_chart = 1
    for page, sheet in sheets:
        writer = PageWriter(sheet, job, language, 1)
        parameters = _header(writer, job, page.titles[language])
        blocks = []
        for block in page.blocks:
            if isinstance(block.spec, ChartBlock):
                if charts is None:
                    charts = book.create_sheet(sheet_name(words["chart"], book.sheetnames))
                view = results.views[block.path]
                end = chart_data(charts, view, job, language, next_chart)
                placed: Placed = {"chart": len(sheet._charts)}  # type: ignore[attr-defined]
                if view.down:
                    drawn = chart(charts, block.spec, view, job, language, next_chart)
                    sheet.add_chart(drawn, f"A{writer.row}")
                else:
                    placed = {"chart": None}
                placed |= {"x": block.spec.x, "y": block.spec.y, "series": block.spec.series}
                next_chart = end
                writer.row += HEIGHT_ROWS
            else:
                placed = _block(writer, block, results, language)
            blocks.append({"name": block.name, "type": block.spec.type, **placed})
        fit(sheet, 3)  # below the titles
        sheet.sheet_view.showGridLines = False
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True  # type: ignore[union-attr]
        pages.append(
            {"name": page.name, "sheet": sheet.title, "parameters": parameters, "blocks": blocks}
        )
    titles = {}
    for name, rows in results.datasets.items():
        title = sheet_name(f"{words['data']} {name}", book.sheetnames)
        titles[name] = title
        _dataset(book.create_sheet(title), name, rows, job, language)
    if charts is not None:
        fit(charts)
        book.move_sheet(charts, len(book.sheetnames))
    return book, {"language": language, "pages": pages, "datasets": titles}


def _header(writer: PageWriter, job: ReportJob, title: str) -> dict[str, int]:
    """Write the titles and the parameter values; return the row of each parameter."""
    sheet, language = writer.sheet, writer.language
    put(sheet.cell(1, 1), job.titles[language], language)
    sheet.cell(1, 1).font = TITLE
    put(sheet.cell(2, 1), title, language)
    sheet.cell(2, 1).font = HEADING
    found = {}
    for row, parameter in enumerate(job.parameters, 3):
        put(sheet.cell(row, 1), job.label(parameter.name, language), language)
        sheet.cell(row, 1).font = MUTED
        value = parameter.value
        if parameter.type == "date":
            value = dt.date.fromisoformat(value)
        put(sheet.cell(row, 2), value, language)
        sheet.cell(row, 2).alignment = LEFT
        found[parameter.name] = row
    writer.row = 4 + len(job.parameters)
    return found


def _block(writer: PageWriter, block: BlockJob, results: Results, language: str) -> Placed:
    spec = block.spec
    if isinstance(spec, TextBlock):
        return writer.text(str(getattr(spec, f"text_{language}")))
    view = results.views[block.path]
    if isinstance(spec, KpiBlock):
        return writer.kpi(view, writer.job.kpi_label(spec, language))
    if isinstance(spec, PivotBlock):
        return writer.pivot(view, (spec.totals.rows, spec.totals.columns))
    return writer.table(view)


def _dataset(sheet: Worksheet, name: str, rows: Rows, job: ReportJob, language: str) -> None:
    """Write the rows behind the report as an Excel table, which people can filter."""
    taken: list[str] = []
    for column, field in enumerate(rows.columns, 1):
        label = job.label(field, language)
        if label.lower() in taken:
            label = f"{label} [{field}]"  # the columns of a table need different names
        taken.append(label.lower())
        head(sheet.cell(1, column), label)
    for number, row in enumerate(rows.rows, 2):
        for column, value in enumerate(row, 1):
            form = job.formatting.numbers.get(rows.columns[column - 1])
            put(sheet.cell(number, column), value, language, form)
    last = max(len(rows.rows) + 1, 2)  # a table has at least one row below its header
    table = Table(displayName=f"tbl_{name}", ref=f"A1:{get_column_letter(len(rows.columns))}{last}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    sheet.add_table(table)
    sheet.freeze_panes = "A2"
    fit(sheet)
