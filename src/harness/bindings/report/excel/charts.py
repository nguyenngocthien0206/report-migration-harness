"""Native charts over a small table of their own numbers."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

from openpyxl.chart import AreaChart, BarChart, LineChart, PieChart, Reference, ScatterChart, Series
from openpyxl.worksheet.worksheet import Worksheet

from harness.bindings.report.excel.style import WORDS, head, put
from harness.core.artifacts.reporting import ChartBlock
from harness.core.report.compute import key_text, place
from harness.core.report.models import ReportJob, View

HEIGHT_ROWS = 18
CHARTS: dict[str, Callable[[], Any]] = {
    "area": AreaChart,
    "bar": BarChart,
    "column": BarChart,
    "line": LineChart,
    "pie": PieChart,
    "scatter": ScatterChart,
}


def chart_data(sheet: Worksheet, view: View, job: ReportJob, language: str, row: int) -> int:
    """Write the numbers of a chart: `x` in the first column, one column per series."""
    (x,), (y,) = view.row_fields, view.fields
    head(sheet.cell(row, 1), job.label(x, language))
    for column, keys in enumerate(view.across, 2):
        name = _text(keys[0]) if keys else job.label(y, language)
        head(sheet.cell(row, column), name)
    for number, down in enumerate(view.down, 1):
        value = down[0]
        numeric = isinstance(value, int | float) and not isinstance(value, bool)
        put(sheet.cell(row + number, 1), value if numeric else _text(value), language)
        for column, keys in enumerate(view.across, 2):
            where = tuple(sorted((*place((x,), down), *place(view.column_fields, keys))))
            shown = view.cells.get((where, y))
            put(sheet.cell(row + number, column), shown, language, job.formatting.numbers.get(y))
    return row + len(view.down) + 2


def _text(value: Any) -> str:
    return key_text(value)


def _none_below_zero(view: View) -> bool:
    return all(
        value >= 0 for value in view.cells.values() if isinstance(value, int | float | Decimal)
    )


def chart(
    data: Worksheet, spec: ChartBlock, view: View, job: ReportJob, language: str, row: int
) -> Any:
    """Return a chart that shows the table at `row` of the data sheet."""
    made = CHARTS[spec.chart]()
    if isinstance(made, BarChart):
        made.type = "col" if spec.chart == "column" else "bar"
        made.grouping = "clustered"
    made.title = job.label(spec.y, language)
    made.title.overlay = False
    made.height, made.width = 8.5, 17
    last = row + len(view.down)
    categories = Reference(data, min_col=1, min_row=row + 1, max_row=last)
    for column in range(2, 2 + len(view.across)):
        values = Reference(data, min_col=column, min_row=row, max_row=last)
        if isinstance(made, ScatterChart):
            made.series.append(Series(values, categories, title_from_data=True))
        else:
            made.add_data(values, titles_from_data=True)
    if not isinstance(made, ScatterChart):
        made.set_categories(categories)
    if isinstance(made, LineChart):
        for line in made.series:
            line.smooth = False  # a curve shows values that nobody computed
    if not isinstance(made, PieChart):
        # Without these, newer Excel versions draw no axes (`docs/REFERENCES.md`).
        made.x_axis.delete = made.y_axis.delete = False
        made.x_axis.title = job.label(spec.x, language)
        made.x_axis.title.overlay = made.x_axis.title.overlay or False
        number_format = job.formatting.numbers.get(spec.y)
        if number_format:
            made.y_axis.number_format = number_format
            made.y_axis.numFmt.sourceLinked = False
        if isinstance(made, BarChart | AreaChart) and _none_below_zero(view):
            made.y_axis.scaling.min = 0  # a bar that starts elsewhere misleads
    if spec.series is None and not isinstance(made, PieChart):
        made.legend = None
    elif made.legend is not None:
        made.legend.overlay = False
    return made


__all__ = ["HEIGHT_ROWS", "WORDS", "chart", "chart_data"]
