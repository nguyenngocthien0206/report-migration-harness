"""The 8 workbooks: pasted exports plus the logic that people added in Excel."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table as ExcelTable
from openpyxl.worksheet.table import TableColumn, TableFormula, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from estate.catalog import REPORTS
from estate.data import Estate
from estate.data_telco import TEST_PREFIXES
from estate.expected import oracle, report
from estate.tables import Table
from estate.workbooks import macros
from estate.workbooks.mashup import Query
from estate.workbooks.package import Extras, finish
from estate.workbooks.pivot import DataField, Pivot, column_letter
from estate.workbooks.roas import roas_workbook

DATA, VIEW = "Data", "Bao cao"
TABLE = "tblData"
TWO_DECIMALS = 4  # number format `#,##0.00`
RECHARGE_QUERY = Query(
    "NapTien",
    """
let
    Source = Sql.Database("legacy-sql02", "BssDB"),
    Export = Source{[Schema="dbo",Item="vw_ExportRechargeDaily"]}[Data],
    HalfYear = Table.SelectRows(Export, each [RechargeHourUtc] >= #datetime(2025, 12, 31, 17, 0, 0)
        and [RechargeHourUtc] <= #datetime(2026, 6, 30, 16, 0, 0)),
    LocalHour = Table.AddColumn(HalfYear, "RechargeHourLocal",
        each [RechargeHourUtc] + #duration(0, 7, 0, 0), type datetime),
    LocalDay = Table.AddColumn(LocalHour, "RechargeDate",
        each DateTime.Date([RechargeHourLocal]), type date)
in
    LocalDay
""",
)


def _value(value: Any) -> Any:
    return float(value) if isinstance(value, Decimal) else value


def _fill(sheet: Worksheet, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> None:
    sheet.append(list(columns))
    _widths(sheet, [max(len(name) + 4, 14) for name in columns])
    for row in rows:
        sheet.append([_value(value) for value in row])


def _widths(sheet: Worksheet, widths: Sequence[int]) -> None:
    for column, width in enumerate(widths, start=1):
        sheet.column_dimensions[column_letter(column)].width = width


def _start(estate: Estate, report_id: str, extra: str | None = None) -> tuple[Workbook, Table]:
    """Return a workbook with the pasted export, and the export."""
    table = oracle(estate, report_id, REPORTS[report_id].cases[0].name)
    return _book(table, extra), table


def _book(table: Table, extra: str | None = None) -> Workbook:
    """Return a workbook whose first sheet holds the table `tblData`."""
    workbook = Workbook()
    sheet = workbook.worksheets[0]
    sheet.title = DATA
    _fill(sheet, table.columns, table.rows)
    if extra:
        sheet.cell(1, len(table.columns) + 1, extra)
        sheet.column_dimensions[column_letter(len(table.columns) + 1)].width = len(extra) + 4
    _as_table(sheet)
    return workbook


def _as_table(sheet: Worksheet) -> ExcelTable:
    last = f"{column_letter(sheet.max_column)}{sheet.max_row}"
    table = ExcelTable(name=TABLE, displayName=TABLE, ref=f"A1:{last}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    sheet.add_table(table)
    table._initialise_columns()
    for column, cell in zip(table.tableColumns, sheet[1], strict=True):
        column.name = str(cell.value)
    return table


def _formula_column(
    sheet: Worksheet, name: str, formula: str, values: Sequence[Decimal]
) -> dict[tuple[str, str], float | str]:
    """Fill the last column with one table formula and return its results."""
    at = sheet.max_column
    column: TableColumn = sheet.tables[TABLE].tableColumns[at - 1]
    column.calculatedColumnFormula = TableFormula(attr_text=formula)
    cached: dict[tuple[str, str], float | str] = {}
    for row, value in enumerate(values, start=2):
        sheet.cell(row, at, f"={formula}")
        cached[sheet.title, f"{column_letter(at)}{row}"] = float(value)
    if sheet.cell(1, at).value != name:
        raise ValueError(f"The last column is not {name}.")
    return cached


def _add_view(workbook: Workbook, pivot: Pivot, title: str) -> Worksheet:
    """Add the sheet that people read, with the numbers of the pivot."""
    sheet = workbook.create_sheet(pivot.sheet)
    sheet["A1"] = title
    if pivot.page:
        sheet["A2"], sheet["B2"] = pivot.page, "(Multiple Items)"
        if pivot.anchor_row < 4:
            raise ValueError("A page filter needs an empty row below it.")
    for down, line in enumerate(pivot.cells()):
        for right, value in enumerate(line, start=1):
            if value is not None:
                cell = sheet.cell(pivot.anchor_row + down, right, value)
                if isinstance(value, int | float):
                    cell.number_format = "#,##0.00" if _decimals(pivot, right) else "#,##0"
    _widths(sheet, [18] * max(len(line) for line in pivot.cells()))
    return sheet


def _decimals(pivot: Pivot, column: int) -> bool:
    value = pivot.values[(column - 2) % len(pivot.values)]
    return value.number_format == TWO_DECIMALS


def _chart(sheet: Worksheet, title: str, values: Reference, names: Reference, at: str) -> None:
    chart = BarChart()
    chart.type = "col"
    chart.title = title
    chart.legend = None  # one series, named by the title
    chart.add_data(values)
    chart.set_categories(names)
    sheet.add_chart(chart, at)


def monthly_revenue(estate: Estate) -> bytes:
    """RET-001: rounds each sum, then a pivot by region and month."""
    workbook, table = _start(estate, "RET-001", "NetRevenue")
    rounded = report(estate, "RET-001", "h1_2026")
    net = [row["NetRevenue"] for row in rounded.dicts()]
    formula = f"ROUND({TABLE}[[#This Row],[NetRevenueRaw]],0)"
    cached = _formula_column(workbook[DATA], "NetRevenue", formula, net)
    source = Table((*table.columns, "NetRevenue"), _with(table, net))
    pivot = Pivot(
        "pvtRevenue",
        VIEW,
        TABLE,
        source,
        row="Region",
        column="ReportMonth",
        values=(
            DataField("NetRevenue", "Doanh thu thuan"),
            DataField("OrderCount", "So don hang"),
        ),
    )
    sheet = _add_view(workbook, pivot, "Doanh thu thuần theo vùng")
    first = pivot.anchor_row + pivot.header_rows
    last = first + len(pivot.items("Region")) - 1
    total = 2 + len(pivot.items("ReportMonth")) * len(pivot.values)  # grand total of the revenue
    _chart(
        sheet,
        "Doanh thu thuần theo vùng",
        Reference(sheet, min_col=total, min_row=first, max_row=last),
        Reference(sheet, min_col=1, min_row=first, max_row=last),
        "A12",
    )
    return finish(workbook, Extras(cached, [pivot]))


def _with(table: Table, column: Sequence[Any]) -> tuple[tuple[Any, ...], ...]:
    return tuple((*row, value) for row, value in zip(table.rows, column, strict=True))


def top_products(estate: Estate) -> bytes:
    """RET-002: the pivot hides gifts."""
    workbook, table = _start(estate, "RET-002")
    pivot = Pivot(
        "pvtProducts",
        VIEW,
        TABLE,
        table,
        row="ProductCode",
        page="CategoryCode",
        hidden=frozenset({"GIFT"}),
        anchor_row=4,
        values=(
            DataField("QuantityNet", "So luong"),
            DataField("RevenueNetVND", "Doanh thu"),
        ),
    )
    _add_view(workbook, pivot, "Top sản phẩm (không tính quà tặng)")
    return finish(workbook, Extras(pivots=[pivot]))


def inventory_turnover(estate: Estate) -> bytes:
    """RET-003: a macro copied the export and deleted closed stores."""
    workbook, _ = _start(estate, "RET-003")
    shown = report(estate, "RET-003", "2026q2")
    _fill(workbook.create_sheet(VIEW), shown.columns, shown.rows)
    return _with_macro(workbook, macros.CLOSED_STORES, Extras())


def _with_macro(workbook: Workbook, code: str, extras: Extras) -> bytes:
    workbook.code_name = "ThisWorkbook"
    for number, sheet in enumerate(workbook.worksheets, start=1):
        sheet.sheet_properties.codeName = f"Sheet{number}"
    extras.modules = macros.modules(code, len(workbook.worksheets))
    return finish(workbook, extras)


def arpu(estate: Estate) -> bytes:
    """TEL-001: thousand VND, and a pivot that hides test SIM prefixes."""
    workbook, table = _start(estate, "TEL-001", "RevenueKVND")
    thousands = [row["RevenueVND"] / 1000 for row in table.dicts()]
    formula = f"{TABLE}[[#This Row],[RevenueVND]]/1000"
    cached = _formula_column(workbook[DATA], "RevenueKVND", formula, thousands)
    sims = workbook.create_sheet("SIM test")
    _fill(sims, ("MsisdnPrefix", "GhiChu"), [(code, "SIM test nội bộ") for code in TEST_PREFIXES])
    pivot = Pivot(
        "pvtArpu",
        VIEW,
        TABLE,
        Table((*table.columns, "RevenueKVND"), _with(table, thousands)),
        row="ReportMonth",
        page="MsisdnPrefix",
        hidden=frozenset(TEST_PREFIXES),
        anchor_row=4,
        values=(
            DataField("RevenueKVND", "Doanh thu (nghin dong)", TWO_DECIMALS),
            DataField("AvgDailyActives", "Thue bao hoat dong", TWO_DECIMALS),
            DataField(
                "ARPU",
                "ARPU (nghin dong)",
                TWO_DECIMALS,
                formula=("RevenueKVND", "AvgDailyActives"),
            ),
        ),
    )
    _add_view(workbook, pivot, "ARPU theo tháng (không tính SIM test)")
    return finish(workbook, Extras(cached, [pivot]))


def churn(estate: Estate) -> bytes:
    """TEL-002: the numbers as exported, with a chart."""
    workbook, table = _start(estate, "TEL-002")
    data, sheet = workbook[DATA], workbook.create_sheet(VIEW)
    sheet["A1"] = "Tỷ lệ rời mạng theo loại thuê bao"
    rate, kind = table.columns.index("ChurnRate") + 1, table.columns.index("SubscriptionType") + 1
    _chart(
        sheet,
        "Tỷ lệ rời mạng",
        Reference(data, min_col=rate, min_row=2, max_row=data.max_row),
        Reference(data, min_col=kind, min_row=2, max_row=data.max_row),
        "A3",
    )
    return finish(workbook, Extras())


def recharge(estate: Estate) -> bytes:
    """TEL-003: Power Query moves UTC hours to UTC+7 before the pivot groups by day."""
    table = oracle(estate, "TEL-003", "h1_2026")
    at = table.columns.index("RechargeHourUtc")
    columns = (*table.columns, "RechargeHourLocal", "RechargeDate")
    hours = [row[at] + dt.timedelta(hours=7) for row in table.rows]
    rows = tuple((*row, hour, hour.date()) for row, hour in zip(table.rows, hours, strict=True))
    result = Table(columns, rows)
    workbook = _book(result)
    data = workbook[DATA]
    last = f"${column_letter(len(columns))}${len(rows) + 1}"
    name = DefinedName("ExternalData_1", attr_text=f"{DATA}!$A$1:{last}", hidden=True)
    data.defined_names[name.name] = name
    pivot = Pivot(
        "pvtChannel",
        VIEW,
        TABLE,
        result,
        row="RechargeDate",
        column="Channel",
        values=(DataField("AmountVND", "So tien"),),
    )
    _add_view(workbook, pivot, "Nạp tiền theo kênh")
    return finish(workbook, Extras(pivots=[pivot], query=RECHARGE_QUERY))


def conversions(estate: Estate) -> bytes:
    """MKT-002: a macro copied the export and removed duplicate orders."""
    workbook, table = _start(estate, "MKT-002")
    seen: set[str] = set()
    unique = []
    for row in table.rows:
        if row[0] not in seen:
            seen.add(row[0])
            unique.append(row)
    clean = workbook.create_sheet("Khong trung")
    _fill(clean, table.columns, unique)
    last = f"${column_letter(len(table.columns))}${len(unique) + 1}"
    name = "VungKhongTrung"
    workbook.defined_names[name] = DefinedName(name, attr_text=f"'Khong trung'!$A$1:{last}")
    pivot = Pivot(
        "pvtChannel",
        VIEW,
        name,
        Table(table.columns, tuple(unique)),
        row="Channel",
        values=(
            DataField("OrderID", "So don hang", count=True),
            DataField("RevenueVND", "Doanh thu"),
        ),
    )
    _add_view(workbook, pivot, "Chuyển đổi theo kênh")
    return _with_macro(workbook, macros.DUPLICATES, Extras(pivots=[pivot]))


def workbook_files(estate: Estate) -> dict[str, bytes]:
    """Return every workbook, and the module text that people exported from the macro workbooks."""
    files = {
        "RET-001": monthly_revenue(estate),
        "RET-002": top_products(estate),
        "RET-003": inventory_turnover(estate),
        "TEL-001": arpu(estate),
        "TEL-002": churn(estate),
        "TEL-003": recharge(estate),
        "MKT-001": roas_workbook(estate),
        "MKT-002": conversions(estate),
    }
    found = {REPORTS[report_id].workbook: data for report_id, data in files.items()}
    for report_id, code in (("RET-003", macros.CLOSED_STORES), ("MKT-002", macros.DUPLICATES)):
        module = macros.standard_module(code)
        path = f"{REPORTS[report_id].workbook}.vba/{module.name}.bas"
        found[path] = module.source().encode("ascii")
    return found
