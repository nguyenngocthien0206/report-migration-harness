"""Reads what a person sees in a rendered workbook: cells, and the ranges that charts draw."""

from __future__ import annotations

import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.chart import ScatterChart
from openpyxl.chart.chartspace import ChartSpace
from openpyxl.utils.cell import range_boundaries
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.xml.functions import fromstring

from harness.core.report.compute import place, row_place
from harness.core.report.models import Cells
from harness.errors import CheckFailedError
from harness.interfaces import ReportOutput, ShownBlock, ShownData


def read_output(path: Path, layout: Mapping[str, Any]) -> ReportOutput:
    """Read one workbook. A page whose sheet is gone is no page."""
    book = load_workbook(path)
    axes = _axes(path)
    title, parameters = "", {}
    pages, blocks = [], []
    for page in layout["pages"]:
        if page["sheet"] not in book.sheetnames:
            continue
        sheet = book[page["sheet"]]
        pages.append(page["name"])
        title = title or str(sheet.cell(1, 1).value)
        for name, row in page["parameters"].items():
            parameters[name] = sheet.cell(row, 2).value
        blocks += [_block(book, sheet, page["name"], item, axes) for item in page["blocks"]]
    data = {
        name: _data(book[title])
        for name, title in layout["datasets"].items()
        if title in book.sheetnames
    }
    return ReportOutput(layout["language"], title, parameters, tuple(pages), tuple(blocks), data)


def _data(sheet: Worksheet) -> ShownData:
    titles, *rows = sheet.iter_rows(values_only=True)
    return ShownData(tuple(str(title) for title in titles), tuple(rows))


def _block(
    book: Workbook,
    sheet: Worksheet,
    page: str,
    item: Mapping[str, Any],
    axes: Mapping[str, str],
) -> ShownBlock:
    kind = str(item["type"])
    if kind == "text":
        text = str(sheet.cell(item["row"], 1).value or "")
        return ShownBlock(page, item["name"], kind, text=text)
    if kind == "kpi":
        cells: Cells = {((), item["field"]): sheet.cell(item["row"], 1).value}
        labels = {item["field"]: _title(sheet, item["row"] - 1, 1)}
    elif kind == "table":
        cells = _table(sheet, item)
        labels = {name: _title(sheet, item["row"], at) for at, name in enumerate(item["fields"], 1)}
    elif kind == "pivot":
        cells, labels = _pivot(sheet, item), _pivot_titles(sheet, item)
    else:
        cells, labels = _chart(book, sheet, item), _chart_titles(sheet, item, axes)
    return ShownBlock(page, item["name"], kind, cells, labels=labels)


def _title(sheet: Worksheet, row: int, column: int) -> str:
    return str(sheet.cell(row, column).value or "")


def _pivot_titles(sheet: Worksheet, item: Mapping[str, Any]) -> dict[str, str]:
    """Read the titles of the keys, and those of the values above every column."""
    left, fields = len(item["row_fields"]), item["fields"]
    header = item["row"] + len(item["column_fields"])
    found = {name: _title(sheet, header, at) for at, name in enumerate(item["row_fields"], 1)}
    if left:
        for at, name in enumerate(item["column_fields"]):
            found[name] = _title(sheet, item["row"] + at, left)
    for number, name in enumerate(fields):
        titles = [
            _title(sheet, header, left + 1 + across * len(fields) + number)
            for across in range(item["across"] + item["row_total"])
        ]
        found[name] = " / ".join(dict.fromkeys(titles))
    return found


def _axes(path: Path) -> dict[str, str]:
    """Return the title of the category axis of each chart, by the numbers of its first series.

    openpyxl forgets the axes of an area chart that it reads, so they are read from the file.
    """
    found = {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.startswith("xl/charts/chart"):
                continue
            plot = ChartSpace.from_tree(fromstring(archive.read(name))).chart.plotArea
            titles = [_written(axis.title) for axis in plot._axes if axis.tagname == "catAx"]
            if titles:
                found[plot._charts[0].ser[0].val.numRef.f] = titles[0]
    return found


def _chart_titles(
    sheet: Worksheet, item: Mapping[str, Any], axes: Mapping[str, str]
) -> dict[str, str]:
    charts = sheet._charts  # type: ignore[attr-defined]
    if item["chart"] is None or item["chart"] >= len(charts):
        return {}
    drawn = charts[item["chart"]]
    found = {item["y"]: _written(drawn.title)}
    if isinstance(drawn, ScatterChart):
        found[item["x"]] = _written(drawn.x_axis.title)
    elif (axis := axes.get(drawn.ser[0].val.numRef.f)) is not None:
        found[item["x"]] = axis
    return found


def _written(title: Any) -> str:
    """Return the text of a chart title."""
    if title is None or title.tx is None or title.tx.rich is None:
        return ""
    return "".join(run.t for part in title.tx.rich.p for run in part.r or [])


def _table(sheet: Worksheet, item: Mapping[str, Any]) -> Cells:
    return {
        (row_place(at), name): sheet.cell(item["row"] + at, column).value
        for at in range(1, item["rows"] + 1)
        for column, name in enumerate(item["fields"], 1)
    }


def _pivot(sheet: Worksheet, item: Mapping[str, Any]) -> Cells:
    row_fields, column_fields = item["row_fields"], item["column_fields"]
    fields, left = item["fields"], len(row_fields)
    header = item["row"] + len(column_fields)
    cells: Cells = {}
    for down in range(item["down"] + item["column_total"]):
        line = header + 1 + down
        total = down >= item["down"]
        keys = [] if total else [sheet.cell(line, at + 1).value for at in range(left)]
        rows = () if total else place(row_fields, keys)
        for across in range(item["across"] + item["row_total"]):
            first = left + 1 + across * len(fields)
            names = [sheet.cell(item["row"] + at, first).value for at in range(len(column_fields))]
            columns = () if across >= item["across"] else place(column_fields, names)
            for number, name in enumerate(fields):
                value = sheet.cell(line, first + number).value
                if value is not None:
                    cells[(tuple(sorted((*rows, *columns))), name)] = value
    return cells


def _chart(book: Workbook, sheet: Worksheet, item: Mapping[str, Any]) -> Cells:
    """Follow the references of the chart itself, so that a chart of other cells is found."""
    if item["chart"] is None:
        return {}
    charts = sheet._charts  # type: ignore[attr-defined]
    if item["chart"] >= len(charts):
        raise CheckFailedError(f"`{sheet.title}` has no chart for `{item['name']}`.")
    cells: Cells = {}
    for series in charts[item["chart"]].ser:
        points = series.xVal if series.xVal is not None else series.cat
        numbers = series.yVal if series.yVal is not None else series.val
        source = points.numRef or points.strRef
        keys = _values(book, source.f)
        names = _values(book, series.tx.strRef.f)
        for key, value in zip(keys, _values(book, numbers.numRef.f), strict=True):
            if value is None:
                continue
            columns = place((item["series"],), names) if item["series"] else ()
            where = tuple(sorted((*place((item["x"],), [key]), *columns)))
            cells[(where, item["y"])] = value
    return cells


def _values(book: Workbook, ref: str) -> list[Any]:
    sheet, _, area = ref.rpartition("!")
    left, top, right, bottom = range_boundaries(area.replace("$", ""))
    found = book[sheet.strip("'").replace("''", "'")]
    return [
        cell for row in found.iter_rows(top, bottom, left, right, values_only=True) for cell in row
    ]
