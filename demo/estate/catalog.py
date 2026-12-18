"""The 8 demo reports of SPEC 15.5: where their logic hides and which cases have golden answers."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

type Parameter = str | int | dt.date
type Place = Literal["sql", "etl", "formula", "pivot_filter", "vba", "power_query", "lookup"]

EXCEL_PLACES: frozenset[Place] = frozenset(
    {"formula", "pivot_filter", "vba", "power_query", "lookup"}
)
AS_OF = dt.date(2026, 7, 3)
FIRST_DAY = dt.date(2026, 1, 1)
LAST_DAY = dt.date(2026, 6, 30)


@dataclass(frozen=True, slots=True)
class Quirk:
    """One hidden rule. `at` is the SQL object, or the sheet, query or VBA procedure."""

    id: str
    place: Place
    at: str
    rule: str


@dataclass(frozen=True, slots=True)
class Between:
    """Rows of a view that belong to a case, by the value of one result column. Bounds included."""

    column: str
    low: str | dt.date | dt.datetime
    high: str | dt.date | dt.datetime


@dataclass(frozen=True, slots=True)
class Case:
    """One call of the object: parameters of a procedure, or a filter on a view."""

    name: str
    parameters: Mapping[str, Parameter] = field(default_factory=dict)
    rows: Between | None = None


@dataclass(frozen=True, slots=True)
class Report:
    """One report: the object that was exported and the workbook that people made from it."""

    id: str
    database: str
    object: str
    kind: Literal["view", "procedure"]
    workbook: str
    cases: tuple[Case, ...]  # the first one is the data pasted into the workbook
    quirks: tuple[Quirk, ...]

    def case(self, name: str) -> Case:
        """Return a case by name."""
        return next(case for case in self.cases if case.name == name)


JUN = dt.date(2026, 6, 30)
H1_MONTHS = Between("ReportMonth", "2026-01", "2026-06")
FEBRUARY = Between("ReportMonth", "2026-02", "2026-02")

REPORTS: dict[str, Report] = {
    report.id: report
    for report in (
        Report(
            "RET-001",
            "SalesDB",
            "vw_ExportMonthlyRevenue",
            "view",
            "Doanh thu theo thang.xlsx",
            (Case("h1_2026", rows=H1_MONTHS), Case("feb_boundary", rows=FEBRUARY)),
            (
                Quirk("vat", "sql", "vw_ExportMonthlyRevenue", "VAT removed with `/ 1.1`"),
                Quirk("pending", "sql", "vw_ExportMonthlyRevenue", "pending orders included"),
                Quirk("cancelled", "sql", "vw_ExportMonthlyRevenue", "cancelled orders excluded"),
                Quirk("deleted", "sql", "vw_ExportMonthlyRevenue", "soft-deleted orders excluded"),
                Quirk("region_trim", "sql", "vw_ExportMonthlyRevenue", "region trimmed"),
                Quirk("round_after_sum", "formula", "Data", "rounded after the sum"),
            ),
        ),
        Report(
            "RET-002",
            "SalesDB",
            "usp_ExportTopProducts",
            "procedure",
            "Top san pham.xlsx",
            (
                Case("q2_2026", {"FromDate": dt.date(2026, 4, 1), "ToDate": JUN, "TopN": 20}),
                Case(
                    "mar_2026",
                    {"FromDate": dt.date(2026, 3, 1), "ToDate": dt.date(2026, 3, 31), "TopN": 10},
                ),
            ),
            (
                Quirk("return_date", "sql", "usp_ExportTopProducts", "returns by return date"),
                Quirk("tie_by_code", "sql", "usp_ExportTopProducts", "ties by product code"),
                Quirk("gift_excluded", "pivot_filter", "Bao cao", "gift category hidden"),
            ),
        ),
        Report(
            "RET-003",
            "SalesDB",
            "usp_ExportInventoryTurnover",
            "procedure",
            "Vong quay ton kho.xlsm",
            (Case("2026q2", {"Quarter": "2026Q2"}), Case("2026q1", {"Quarter": "2026Q1"})),
            (
                Quirk(
                    "average_of_ends",
                    "sql",
                    "usp_ExportInventoryTurnover",
                    "average of the snapshots at quarter start and end",
                ),
                Quirk("closed_stores", "vba", "XoaCuaHangDong", "rows of closed stores deleted"),
            ),
        ),
        Report(
            "TEL-001",
            "BssDB",
            "vw_ExportArpu",
            "view",
            "ARPU.xlsx",
            (Case("h1_2026", rows=H1_MONTHS), Case("feb_boundary", rows=FEBRUARY)),
            (
                Quirk("daily_actives", "sql", "vw_ExportArpu", "average daily actives"),
                Quirk("thousand_vnd", "formula", "Data", "revenue in thousand VND"),
                Quirk("test_sims", "pivot_filter", "Bao cao", "test SIM prefixes hidden"),
            ),
        ),
        Report(
            "TEL-002",
            "BssDB",
            "usp_ExportChurn",
            "procedure",
            "Churn.xlsx",
            (
                Case("jun_2026", {"MonthEnd": JUN}),
                Case("feb_2026", {"MonthEnd": dt.date(2026, 2, 28)}),
            ),
            (
                Quirk("no_recharge_90_days", "sql", "usp_ExportChurn", "no recharge in 90 days"),
                Quirk("active_at_start", "sql", "usp_ExportChurn", "active at month start"),
                Quirk("port_outs", "etl", "usp_LoadSubscriberDaily", "port-outs are churn"),
            ),
        ),
        Report(
            "TEL-003",
            "BssDB",
            "vw_ExportRechargeDaily",
            "view",
            "Nap tien theo kenh.xlsx",
            (
                Case(
                    "h1_2026",
                    rows=Between(
                        "RechargeHourUtc",
                        dt.datetime(2025, 12, 31, 17),
                        dt.datetime(2026, 6, 30, 16),
                    ),
                ),
                Case(
                    "first_of_june",
                    rows=Between(
                        "RechargeHourUtc",
                        dt.datetime(2026, 5, 31, 17),
                        dt.datetime(2026, 6, 1, 16),
                    ),
                ),
            ),
            (
                Quirk("other_channel", "sql", "vw_ExportRechargeDaily", "unmapped codes to OTHER"),
                Quirk("local_day", "power_query", "NapTien", "7 hours added to UTC"),
            ),
        ),
        Report(
            "MKT-001",
            "MktDB",
            "usp_ExportCampaignSpendRevenue",
            "procedure",
            "ROAS.xls",
            (Case("jun_2026", {"Month": "2026-06"}), Case("feb_2026", {"Month": "2026-02"})),
            (
                Quirk("last_touch_7_days", "sql", "usp_ExportCampaignSpendRevenue", "last touch"),
                Quirk("paused", "sql", "usp_ExportCampaignSpendRevenue", "paused included"),
                Quirk("first_day_fx", "lookup", "Ty gia", "rate of the first day of the month"),
            ),
        ),
        Report(
            "MKT-002",
            "MktDB",
            "vw_ExportTouchpointConversions",
            "view",
            "Chuyen doi theo kenh.xlsm",
            (
                Case("h1_2026", rows=Between("ConversionDate", FIRST_DAY, LAST_DAY)),
                Case(
                    "feb_boundary",
                    rows=Between("ConversionDate", dt.date(2026, 2, 1), dt.date(2026, 2, 28)),
                ),
            ),
            (
                Quirk(
                    "direct_only_if_sole",
                    "sql",
                    "vw_ExportTouchpointConversions",
                    "direct only without another channel",
                ),
                Quirk(
                    "lookback_30_days", "sql", "vw_ExportTouchpointConversions", "30-day lookback"
                ),
                Quirk("duplicates", "vba", "XoaTrung", "duplicates of `OrderID` removed"),
            ),
        ),
    )
}
