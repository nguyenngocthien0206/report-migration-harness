"""Every Excel-located quirk of SPEC 15.5 is in the workbook bundle, with its location.

Solved when (excel-logic-extraction): every Excel-located quirk in SPEC 15.5 is present in the
workbook bundle with its location.

The expectations are written by hand from SPEC 15.5, `demo/README.md` ("Workbooks") and
`demo/estate/workbooks/books.py`, independently of the golden files. A location is a sheet with
cells, a pivot name, a Power Query step name, or a VBA module with its procedure.

TEL-001 test SIMs and MKT-001 FX rates (Q-067): a hand-kept sheet has `sheets[].manual: true`; a
page filter that hides exactly the items listed on such a sheet names that range in
`filters[].reference_data`; a lookup into such a sheet carries the flag `hidden_reference_data`.
"""

from __future__ import annotations

import functools
from typing import Any

import openpyxl
import pytest
import workbook_fixtures
from workbook_support import (
    FILES,
    FOLDER,
    MACROS,
    OBJECTS,
    PIVOTS,
    WORKBOOKS,
    bundle,
    needs_soffice,
)

from estate.data_telco import TEST_PREFIXES
from harness.core.oracle import file_digest

scanned_run = workbook_fixtures.scanned_run
scanned = workbook_fixtures.scanned
standalone = workbook_fixtures.standalone

SHEETS = {
    "RET-001": ["Data", "Bao cao"],
    "RET-002": ["Data", "Bao cao"],
    "RET-003": ["Data", "Bao cao"],
    "TEL-001": ["Data", "SIM test", "Bao cao"],
    "TEL-002": ["Data", "Bao cao"],
    "TEL-003": ["Data", "Bao cao"],
    "MKT-001": ["Data", "Ty gia"],
    "MKT-002": ["Data", "Khong trung", "Bao cao"],
}
MANUAL = {"TEL-001": {"SIM test"}, "MKT-001": {"Ty gia"}}
CHARTS = {  # sheet, title, series_from
    "RET-001": [("Bao cao", "Doanh thu thuần theo vùng", "pvtRevenue")],
    "TEL-002": [("Bao cao", "Tỷ lệ rời mạng", "'Data'!$E$2:$E$3")],
}
OOXML = [pytest.param(r, id=r) for r in FILES if not FILES[r].endswith(".xls")]
ALL = [pytest.param(r, id=r, marks=[needs_soffice] if r == "MKT-001" else []) for r in FILES]


@functools.cache
def data_sheet(report: str) -> Any:
    return openpyxl.load_workbook(WORKBOOKS / FILES[report], read_only=False)["Data"]


def column(report: str, name: str) -> set[Any]:
    sheet = data_sheet(report)
    header = [cell.value for cell in sheet[1]]
    at = header.index(name)
    return {row[at] for row in sheet.iter_rows(min_row=2, values_only=True)}


def pattern_with(found: Any, function: str) -> dict[str, Any]:
    matches = [f for f in found["formulas"] if function in f["functions"]]
    assert len(matches) == 1, f"one formula pattern with {function}: {found['formulas']}"
    return dict(matches[0])


def pivot(found: Any, name: str) -> dict[str, Any]:
    matches = [p for p in found["pivots"] if p["name"] == name]
    assert len(matches) == 1, f"pivot {name}: {[p['name'] for p in found['pivots']]}"
    return dict(matches[0])


def operations(found: Any, report: str) -> list[str]:
    vba = found["vba"]
    assert vba["detected"] is True
    (module,) = vba["modules"]
    assert module["module"] == "Module1"
    assert module["procedures"] == [MACROS[report]]
    return list(module["operations"])


# --- the quirks of SPEC 15.5 ----------------------------------------------------------------------


def test_ret_001_rounding_after_sum_is_a_formula_on_data(standalone: dict[str, Any]) -> None:
    """Rounding after sum [Excel formula]."""
    found = pattern_with(bundle(standalone, "RET-001"), "ROUND")
    last = data_sheet("RET-001").max_row
    assert found["pattern"] == "=ROUND(tblData[@NetRevenueRaw],0)"
    assert (found["sheet"], found["cells"]) == ("Data", f"E2:E{last}")
    assert found["added_column"] == "NetRevenue"
    assert "business_logic_candidate" in found["flags"]
    assert any("NetRevenueRaw" in reference for reference in found["references"])


def test_ret_002_gift_category_is_hidden_by_a_page_filter(standalone: dict[str, Any]) -> None:
    """Gift category excluded [Excel pivot filter]."""
    found = pivot(bundle(standalone, "RET-002"), "pvtProducts")
    categories = column("RET-002", "CategoryCode")
    assert "GIFT" in categories, "the export has gifts, so the filter matters"
    (page,) = found["filters"]
    assert page["field"] == "CategoryCode"
    assert set(page["selected"]) == categories - {"GIFT"}
    assert found["sheet"] == "Bao cao"
    assert found["rows"] == ["ProductCode"]


def test_ret_003_vba_deletes_closed_stores(standalone: dict[str, Any]) -> None:
    """Closed stores excluded [Excel VBA deletes rows]."""
    found = operations(bundle(standalone, "RET-003"), "RET-003")
    deletes = [op for op in found if "Delete" in op]
    assert deletes, f"no row deletion in {found}"
    assert all("XoaCuaHangDong" in op for op in deletes), "an operation names its procedure"
    assert any("CLOSED" in op for op in deletes), "the condition of the deletion is kept"


def test_tel_001_revenue_in_thousands_is_a_formula(standalone: dict[str, Any]) -> None:
    """Revenue shown in thousand VND [Excel formula]."""
    found = bundle(standalone, "TEL-001")
    matches = [f for f in found["formulas"] if "/1000" in f["pattern"]]
    assert len(matches) == 1, found["formulas"]
    (formula,) = matches
    last = data_sheet("TEL-001").max_row
    assert formula["pattern"] == "=tblData[@RevenueVND]/1000"
    assert (formula["sheet"], formula["cells"]) == ("Data", f"E2:E{last}")
    assert formula["added_column"] == "RevenueKVND"
    assert "business_logic_candidate" in formula["flags"]


def test_tel_001_test_sims_are_hidden_by_a_filter_over_a_hand_kept_list(
    standalone: dict[str, Any],
) -> None:
    """Test SIM prefixes excluded [Excel pivot filter + manual list sheet]."""
    found = bundle(standalone, "TEL-001")
    arpu = pivot(found, "pvtArpu")
    (page,) = arpu["filters"]
    prefixes = column("TEL-001", "MsisdnPrefix")
    assert set(TEST_PREFIXES) <= prefixes
    assert page["field"] == "MsisdnPrefix"
    assert set(page["selected"]) == prefixes - set(TEST_PREFIXES)
    assert page["reference_data"] == f"'SIM test'!A2:A{1 + len(TEST_PREFIXES)}"
    sheets = {sheet["name"]: sheet for sheet in found["sheets"]}
    assert sheets["SIM test"].get("manual") is True


def test_tel_001_arpu_is_a_calculated_field(standalone: dict[str, Any]) -> None:
    arpu = pivot(bundle(standalone, "TEL-001"), "pvtArpu")
    (field,) = arpu["calculated_fields"]
    assert field["name"] == "ARPU"
    assert "RevenueKVND" in field["formula"] and "AvgDailyActives" in field["formula"]
    assert [value["field"] for value in arpu["values"]] == [
        "RevenueKVND",
        "AvgDailyActives",
        "ARPU",
    ]


def test_tel_003_power_query_adds_seven_hours(standalone: dict[str, Any]) -> None:
    """Source timestamps UTC, business day UTC+7 [Power Query adds 7 hours]."""
    found = bundle(standalone, "TEL-003")
    (query,) = found["power_query"]
    assert query["name"] == "NapTien"
    steps = {step["name"]: step for step in query["steps"]}
    assert list(steps) == ["Source", "Export", "HalfYear", "LocalHour", "LocalDay"]
    assert steps["LocalHour"]["transformation"] == "timezone_shift"
    assert "#duration(0, 7, 0, 0)" in steps["LocalHour"]["text"]
    assert steps["HalfYear"]["transformation"] == "filter"
    assert steps["LocalDay"]["transformation"] == "added_column"
    sources = [s for s in found["data_sources"] if s["kind"] == "power_query"]
    assert len(sources) == 1, found["data_sources"]
    assert sources[0]["name"] == "NapTien"
    assert sources[0]["linked_object"] == "BssDB.dbo.vw_ExportRechargeDaily"
    assert sources[0]["link_method"] == "query_text"
    assert "vw_ExportRechargeDaily" in sources[0]["text"]


@needs_soffice
def test_mkt_001_fx_is_looked_up_on_a_hand_kept_sheet(standalone: dict[str, Any]) -> None:
    """USD spend converted with first-day-of-month FX [Excel VLOOKUP into a manual FX sheet]."""
    found = bundle(standalone, "MKT-001")
    lookup = pattern_with(found, "VLOOKUP")
    assert lookup["sheet"] == "Data"
    assert lookup["cells"].startswith("G2:G")
    assert lookup["pattern"].startswith("=RC[-2]*VLOOKUP(RC[-6],'Ty gia'!R2C1:R")
    assert any("Ty gia" in reference for reference in lookup["references"])
    assert "hidden_reference_data" in lookup["flags"]
    sheets = {sheet["name"]: sheet for sheet in found["sheets"]}
    assert sheets["Ty gia"].get("manual") is True
    roas = pattern_with(found, "IF")
    assert (roas["sheet"], roas["cells"][:4]) == ("Data", "H2:H")


def test_mkt_002_vba_removes_duplicate_orders(standalone: dict[str, Any]) -> None:
    """Duplicates removed by order_id [Excel VBA RemoveDuplicates]."""
    found = bundle(standalone, "MKT-002")
    removes = [op for op in operations(found, "MKT-002") if "RemoveDuplicates" in op]
    assert len(removes) == 1
    assert "XoaTrung" in removes[0]
    sheets = {sheet["name"]: sheet for sheet in found["sheets"]}
    assert sheets["Khong trung"].get("manual", False) is False, "a copy made by VBA is no list"
    channel = pivot(found, "pvtChannel")
    assert channel["cache_source"] == "VungKhongTrung", "the pivot reads the deduplicated copy"
    aggregations = {value["field"]: value["aggregation"] for value in channel["values"]}
    assert aggregations == {"OrderID": "count", "RevenueVND": "sum"}


# --- what every bundle holds ----------------------------------------------------------------------


@pytest.mark.parametrize("report", ALL)
def test_sheets_are_listed_in_order(standalone: dict[str, Any], report: str) -> None:
    found = bundle(standalone, report)
    assert [sheet["name"] for sheet in found["sheets"]] == SHEETS[report]
    manual = {sheet["name"] for sheet in found["sheets"] if sheet.get("manual")}
    assert manual == MANUAL.get(report, set())


@pytest.mark.parametrize("report", ALL)
def test_charts(standalone: dict[str, Any], report: str) -> None:
    charts = bundle(standalone, report)["charts"]
    found = [(chart["sheet"], chart.get("title"), chart["series_from"]) for chart in charts]
    assert found == CHARTS.get(report, [])


@pytest.mark.parametrize("report", ALL)
def test_pivots_have_their_names_and_sheets(standalone: dict[str, Any], report: str) -> None:
    pivots = bundle(standalone, report)["pivots"]
    assert [(p["name"], p["sheet"]) for p in pivots] == (
        [(PIVOTS[report], "Bao cao")] if report in PIVOTS else []
    )


@pytest.mark.parametrize("report", ALL)
def test_vba_is_read_only_from_exports(standalone: dict[str, Any], report: str) -> None:
    vba = bundle(standalone, report)["vba"]
    if report not in MACROS:
        assert vba == {"detected": False} or (vba["detected"], vba.get("exports", [])) == (
            False,
            [],
        )
        return
    export = WORKBOOKS / f"{FILES[report]}.vba" / "Module1.bas"
    assert vba["detected"] is True
    assert vba["exports"] == [
        {"path": f"{FOLDER}/{FILES[report]}.vba/Module1.bas", "sha256": file_digest(export)}
    ]
    assert [module["module"] for module in vba["modules"]] == ["Module1"]
    assert all(not module.get("external_connections") for module in vba["modules"])


@pytest.mark.parametrize("report", OOXML)
def test_snapshot_is_the_pasted_export(standalone: dict[str, Any], report: str) -> None:
    """The exported data on `Data`, usable as a `workbook_snapshot` oracle (SPEC 5.4.1)."""
    snapshot = bundle(standalone, report)["snapshot"]
    sheet = data_sheet(report)
    assert snapshot["sheet"] == "Data"
    assert snapshot["range"] == sheet.dimensions
    assert snapshot["rows"] == sheet.max_row - 1
    assert "2026-07-03" in [str(value) for value in snapshot["as_of_hints"].values()], (
        "the day the file was saved is an as-of hint"
    )


@pytest.mark.parametrize("report", ["RET-001", "TEL-001"])
def test_pasted_sheet_is_linked_to_its_export(standalone: dict[str, Any], report: str) -> None:
    sources = [s for s in bundle(standalone, report)["data_sources"] if s["kind"] == "pasted_sheet"]
    linked = [s for s in sources if s.get("linked_object") == OBJECTS[report]]
    assert len(linked) == 1, sources
    assert linked[0]["sheet"] == "Data"
    assert linked[0]["link_method"] == "column_set_match"
    assert 0.8 < linked[0]["confidence"] <= 1
