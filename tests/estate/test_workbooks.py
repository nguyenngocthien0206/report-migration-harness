"""The 8 committed workbooks hold every Excel quirk of SPEC 15.5 at the stated place.

Solved when (legacy-estate): every quirk in SPEC 15.5 exists in the generated SQL or workbook at
the stated location. Files are read with openpyxl and with the readers of `office_files.py`. No
macro, formula or query runs.
"""

from __future__ import annotations

import datetime as dt
import functools
import posixpath
import re
import zipfile
from collections.abc import Callable, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import olefile
import openpyxl
import pytest
from estate_support import (
    EXCEL_QUIRKS,
    WORKBOOKS,
    built,
    differences,
    readme_results,
    same,
    sim_prefixes,
)
from office_files import XlsFile, decompress, power_query, vba_modules

from estate.catalog import REPORTS
from estate.expected import oracle, report

OPEN_XML = [r.id for r in REPORTS.values() if not r.workbook.endswith(".xls")]
MACRO_REPORTS = {"RET-003": "XoaCuaHangDong", "MKT-002": "XoaTrung"}
MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
MACRO_MAIN = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"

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
PIVOTS = {
    "RET-001": "pvtRevenue",
    "RET-002": "pvtProducts",
    "TEL-001": "pvtArpu",
    "TEL-003": "pvtChannel",
    "MKT-002": "pvtChannel",
}
# Columns of the report that name a number in the pivot, and the numbers.
SHOWN = {
    "RET-001": (["Region", "ReportMonth"], ["NetRevenue"]),
    "RET-002": (["ProductCode"], ["RevenueNetVND"]),
    "TEL-001": (["ReportMonth"], ["RevenueKVND", "ARPU"]),
    "TEL-003": (["RechargeDate", "Channel"], ["AmountVND"]),
    "MKT-002": (["Channel"], ["RevenueVND"]),
}


def workbook_path(report_id: str) -> Path:
    return WORKBOOKS / REPORTS[report_id].workbook


@functools.cache
def opened(report_id: str, values: bool = False) -> Any:
    """A workbook as openpyxl sees it: formulas, or the values that Excel saved with them."""
    return openpyxl.load_workbook(workbook_path(report_id), data_only=values)


def part(report_id: str, name: str) -> bytes:
    with zipfile.ZipFile(workbook_path(report_id)) as package:
        return package.read(name)


def parts(report_id: str) -> list[str]:
    with zipfile.ZipFile(workbook_path(report_id)) as package:
        return package.namelist()


def grid(report_id: str, sheet: str) -> list[list[object]]:
    """Values of a sheet. Formulas count with their saved value, except in `.xls`."""
    if report_id == "MKT-001":
        return XlsFile(workbook_path(report_id)).sheets[sheet].rows()
    return [list(row) for row in opened(report_id, values=True)[sheet].iter_rows(values_only=True)]


def below(rows: list[list[object]], header: Sequence[str]) -> list[list[object]]:
    """Rows under a header, up to the first empty one, cut to the columns of the header."""
    at = next(
        (n for n, row in enumerate(rows) if [c for c in row if c][: len(header)] == list(header)),
        None,
    )
    assert at is not None, f"no header {list(header)}"
    start = rows[at].index(header[0])
    found = []
    for row in rows[at + 1 :]:
        cells = row[start : start + len(header)]
        if all(cell is None for cell in cells):
            break
        found.append(cells)
    return found


def first_case(report_id: str) -> str:
    return REPORTS[report_id].cases[0].name


def as_shown(formula: object) -> str:
    """A table formula as Excel shows it. Files hold `[[#This Row],[X]]` where people see `[@X]`."""
    return re.sub(r"\[\[#ThisRow\],\[(\w+)\]\]", r"[@\1]", str(formula).replace(" ", ""))


# --- files --------------------------------------------------------------------------------------


def test_there_are_exactly_the_8_workbooks() -> None:
    found = {path.name for path in WORKBOOKS.iterdir() if path.suffix.startswith(".xl")}
    assert found == {r.workbook for r in REPORTS.values()}
    assert len(found) == 8


@pytest.mark.parametrize("report_id", sorted(SHEETS))
def test_workbook_has_the_sheets_of_the_readme(report_id: str) -> None:
    if report_id == "MKT-001":
        assert XlsFile(workbook_path(report_id)).names == SHEETS[report_id]
    else:
        assert opened(report_id).sheetnames == SHEETS[report_id]


@pytest.mark.parametrize("report_id", sorted(SHEETS))
def test_pasted_data_is_the_oracle_of_the_first_case(report_id: str) -> None:
    table = oracle(built(), report_id, first_case(report_id))
    rows = grid(report_id, "Data")
    assert rows[0][: len(table.columns)] == list(table.columns)
    pasted = [row[: len(table.columns)] for row in rows[1:]]
    assert differences(pasted, table.rows) == []


@pytest.mark.parametrize("report_id", OPEN_XML)
def test_open_xml_files_are_stored_with_one_fixed_time(report_id: str) -> None:
    """Compression and clock would make the bytes differ between machines."""
    with zipfile.ZipFile(workbook_path(report_id)) as package:
        assert package.testzip() is None
        members = package.infolist()
    assert {member.compress_type for member in members} == {zipfile.ZIP_STORED}
    assert len({member.date_time for member in members}) == 1
    assert len({member.filename for member in members}) == len(members)


@pytest.mark.parametrize("report_id", OPEN_XML)
def test_every_formula_has_a_saved_value(report_id: str) -> None:
    for sheet in opened(report_id).worksheets:
        saved = opened(report_id, values=True)[sheet.title]
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    assert saved[cell.coordinate].value is not None, (sheet.title, cell.coordinate)


@pytest.mark.parametrize("report_id", OPEN_XML)
def test_every_relationship_of_a_part_has_its_target(report_id: str) -> None:
    """A missing part is what makes Excel offer to repair a file."""
    names = set(parts(report_id))
    for rels in sorted(name for name in names if name.endswith(".rels")):
        folder = rels.replace("_rels/", "").rpartition("/")[0]
        for tag in re.findall(r"<Relationship\b[^>]*>", part(report_id, rels).decode("utf-8")):
            if 'TargetMode="External"' in tag:
                continue
            found = re.search(r'Target="([^"]+)"', tag)
            assert found
            target = posixpath.normpath(posixpath.join("/", folder, found[1]))
            assert target.lstrip("/") in names, (rels, found[1])


@pytest.mark.parametrize("report_id", ["RET-001", "TEL-002"])
def test_workbook_has_a_chart(report_id: str) -> None:
    assert any(re.fullmatch(r"xl/charts/chart\d+\.xml", name) for name in parts(report_id))


# --- pivots -------------------------------------------------------------------------------------


def pivot(report_id: str) -> Any:
    found = opened(report_id)["Bao cao"]._pivots
    assert [item.name for item in found] == [PIVOTS[report_id]]
    return found[0]


def fields(report_id: str) -> list[str]:
    return [item.name for item in pivot(report_id).cache.cacheFields]


def hidden_items(report_id: str, name: str) -> set[str]:
    """Values of a page field that the saved filter leaves out."""
    definition = pivot(report_id)
    at = fields(report_id).index(name)
    assert at in [page.fld for page in definition.pageFields], f"{name} is not a page filter"
    shared = definition.cache.cacheFields[at].sharedItems._fields
    hidden = {str(shared[i.x].v) for i in definition.pivotFields[at].items if i.h}
    assert hidden < {str(item.v) for item in shared}, "the filter hides everything"
    return hidden


def pivot_cells(report_id: str) -> Any:
    return opened(report_id, values=True)["Bao cao"][pivot(report_id).location.ref]


def test_only_the_documented_workbooks_have_a_pivot() -> None:
    found = {r for r in OPEN_XML if any(s._pivots for s in opened(r).worksheets)}
    assert found == set(PIVOTS)


@pytest.mark.parametrize("report_id", sorted(PIVOTS))
def test_pivot_shows_the_numbers_of_the_report(report_id: str) -> None:
    """Each number stands in the row or column of its labels."""
    labels, numbers = SHOWN[report_id]
    cells = pivot_cells(report_id)
    for row in report(built(), report_id, first_case(report_id)).dicts():
        for name in numbers:
            found = any(
                rounded(cell.value, row[name]) == row[name]
                and all(
                    any(same(other.value, row[label]) for other in neighbours(cells, y, x))
                    for label in labels
                )
                for y, line in enumerate(cells)
                for x, cell in enumerate(line)
                if isinstance(cell.value, int | float)
            )
            assert found, f"{name} of {[row[label] for label in labels]} = {row[name]}"


def rounded(shown: float, like: object) -> Decimal:
    """A cell with the decimals of the report: a calculated field keeps all digits."""
    places = abs(int(Decimal(str(like)).as_tuple().exponent))
    return Decimal(repr(shown)).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def neighbours(cells: Any, y: int, x: int) -> list[Any]:
    """Cells that can name a number: to its left, above it, and above in the first column."""
    above = [line[x] for line in cells[:y]]
    return [*cells[y][:x], *above, *(line[0] for line in cells[:y])]


# --- one check per Excel quirk ------------------------------------------------------------------


def added_column(report_id: str, name: str, formula: str) -> None:
    """A formula column of `tblData` next to the pasted columns, in every row."""
    sheet = opened(report_id)["Data"]
    rows = len(oracle(built(), report_id, first_case(report_id)).rows)
    table = sheet.tables["tblData"]
    names = [column.name for column in table.tableColumns]
    assert name in names
    column = names.index(name) + 1
    assert column > len(readme_results()[report_id])
    assert sheet.cell(1, column).value == name
    found = {as_shown(sheet.cell(row, column).value) for row in range(2, rows + 2)}
    assert found == {formula}
    first, last = table.ref.split(":")
    assert first == "A1"
    assert re.sub(r"\D", "", last) == str(rows + 1)
    # `[@X]` is only how Excel shows it. In a file it counts as damaged.
    assert "@" not in str(sheet.cell(2, column).value)


def saved_column(report_id: str, name: str) -> list[object]:
    rows = grid(report_id, "Data")
    at = rows[0].index(name)
    return [row[at] for row in rows[1:]]


def round_after_sum() -> None:
    added_column("RET-001", "NetRevenue", "=ROUND(tblData[@NetRevenueRaw],0)")
    expected = [row["NetRevenue"] for row in report(built(), "RET-001", "h1_2026").dicts()]
    assert all(map(same, saved_column("RET-001", "NetRevenue"), expected))
    assert opened("RET-001")["Data"].tables["tblData"].ref == "A1:E19"  # as in docs/examples


def gift_excluded() -> None:
    assert hidden_items("RET-002", "CategoryCode") == {"GIFT"}
    table = oracle(built(), "RET-002", first_case("RET-002"))
    gifts = {row["ProductCode"] for row in table.dicts() if row["CategoryCode"] == "GIFT"}
    shown = {cell.value for line in pivot_cells("RET-002") for cell in line}
    assert gifts
    assert not gifts & shown


def closed_stores() -> None:
    text = exported("RET-003")
    assert re.search(r"\bSub XoaCuaHangDong\b", text)
    found = re.search(r'\.Cells\(i, (\d+)\)\.Value = "CLOSED" Then\s+\w+\.Rows\(i\)\.Delete', text)
    assert found
    assert readme_results()["RET-003"][int(found[1]) - 1] == "StoreStatus"
    assert re.search(r"\.Delete\b", text)
    assert {"Data", "Bao cao"} <= set(re.findall(r'"([^"]+)"', text))
    table = report(built(), "RET-003", first_case("RET-003"))
    rows = below(grid("RET-003", "Bao cao"), table.columns)
    assert differences(rows, table.rows) == []


def thousand_vnd() -> None:
    added_column("TEL-001", "RevenueKVND", "=tblData[@RevenueVND]/1000")
    table = oracle(built(), "TEL-001", first_case("TEL-001"))
    expected = [row["RevenueVND"] / 1000 for row in table.dicts()]
    assert all(map(same, saved_column("TEL-001", "RevenueKVND"), expected))
    at = fields("TEL-001").index("ARPU")
    formula = pivot("TEL-001").cache.cacheFields[at].formula
    assert re.sub(r"[\s'\"=]", "", formula) == "RevenueKVND/AvgDailyActives"
    assert at in [item.fld for item in pivot("TEL-001").dataFields]


def hidden_test_sims() -> None:
    _, hidden = sim_prefixes()
    listed = {str(cell) for row in grid("TEL-001", "SIM test") for cell in row if cell is not None}
    assert hidden_items("TEL-001", "MsisdnPrefix") == set(hidden)
    assert set(hidden) <= listed, "the sheet with test SIMs does not explain the filter"


def local_day() -> None:
    text = power_query(workbook_path("TEL-003"))
    assert text is not None
    assert re.search(r"\bshared\s+NapTien\s*=", text)
    assert "RechargeHourUtc" in text
    added = r"\[RechargeHourUtc\]\s*\+\s*#duration\(\s*0\s*,\s*7\s*,\s*0\s*,\s*0\s*\)"
    assert re.search(added, text)


# Tokens as docs/REFERENCES.md derives them from MS-XLS, for the Excel row `rr + 1`. The first
# token of the range is the entry of `Ty gia` in the list of sheets, which `looked_up_sheets` reads.
SPEND_VND = (  # =E2*VLOOKUP(A2,'Ty gia'!$A$2:$B$7,2,FALSE)
    "44 rr 00 04 C0  44 rr 00 00 C0  3B 01 00 01 00 06 00 00 00 01 00  1E 02 00  1D 00"
    "  42 04 66 00  05"
)
ROAS = (  # =IF(G2=0,"",F2/G2)
    "44 rr 00 06 C0  1E 00 00  0B  19 02 07 00  17 00 00  19 08 12 00"
    "  44 rr 00 05 C0  44 rr 00 06 C0  06  19 08 03 00  42 03 01 00"
)


def tokens(formula: str, row: int) -> bytes:
    return bytes.fromhex(formula.replace("rr", f"{row:02X}"))


def first_day_fx() -> None:
    book = XlsFile(workbook_path("MKT-001"))
    data = book.sheets["Data"]
    header = {column: value for (row, column), value in data.values.items() if row == 0}
    assert {"SpendVND", "ROAS"} <= set(header.values())
    campaigns = len(oracle(built(), "MKT-001", first_case("MKT-001")).rows)
    at = {str(name): column for column, name in header.items()}
    letters = {name: at[name] for name in ("SpendMonth", "SpendUSD", "RevenueVND", "SpendVND")}
    assert list(letters.values()) == [0, 4, 5, 6], "the formulas below name these columns"
    for row in range(1, campaigns + 1):
        assert book.looked_up_sheets(data.formulas[row, at["SpendVND"]]) == {"Ty gia"}, row
        assert data.formulas[row, at["SpendVND"]] == tokens(SPEND_VND, row), row
        assert data.formulas[row, at["ROAS"]] == tokens(ROAS, row), row
    shown = report(built(), "MKT-001", first_case("MKT-001")).dicts()
    for row, expected in enumerate(shown, 1):
        for name in ("SpendVND", "ROAS"):
            saved = data.saved[row, at[name]]
            if expected[name] is None:
                assert saved is None, (name, row)
            else:
                assert saved is not None, (name, row)
                assert rounded(saved, expected[name]) == expected[name], (name, row)
    on_sheet = set(book.sheets["Ty gia"].values.values())
    for rate in built().rows("MktDB", "FxRateDaily"):
        first_day = rate["RateDate"].day == 1 and rate["RateDate"].month in (2, 6)
        if first_day and rate["CurrencyCode"] == "USD":
            assert any(same(value, rate["RateVND"]) for value in on_sheet), rate


def duplicates() -> None:
    text = exported("MKT-002")
    assert re.search(r"\bSub XoaTrung\b", text)
    found = re.search(r"\.RemoveDuplicates\s+Columns:=(?:Array\()?(\d+)\)?", text)
    assert found
    columns = readme_results()["MKT-002"]
    assert columns[int(found[1]) - 1] == "OrderID"
    assert {"Data", "Khong trung"} <= set(re.findall(r'"([^"]+)"', text))
    first: dict[str, Sequence[object]] = {}
    for row in oracle(built(), "MKT-002", first_case("MKT-002")).rows:
        first.setdefault(row[0], row)
    rows = below(grid("MKT-002", "Khong trung"), columns)
    assert differences(rows, list(first.values())) == []


CHECKS: dict[str, Callable[[], None]] = {
    "round_after_sum": round_after_sum,
    "gift_excluded": gift_excluded,
    "closed_stores": closed_stores,
    "thousand_vnd": thousand_vnd,
    "test_sims": hidden_test_sims,
    "local_day": local_day,
    "first_day_fx": first_day_fx,
    "duplicates": duplicates,
}


@pytest.mark.parametrize(("report_id", "quirk"), EXCEL_QUIRKS)
def test_quirk_is_in_the_workbook(report_id: str, quirk: str) -> None:
    assert quirk in CHECKS, f"write a check for the new quirk {quirk} of {report_id}"
    CHECKS[quirk]()


# --- VBA ----------------------------------------------------------------------------------------


def export_folder(report_id: str) -> Path:
    path = workbook_path(report_id)
    return path.with_name(f"{path.name}.vba")


def exported(report_id: str) -> str:
    """Text of all modules that a person exported, without comments."""
    files = sorted(export_folder(report_id).glob("*.bas"))
    assert files, f"{export_folder(report_id)} has no exported module"
    text = "\n".join(file.read_text(encoding="utf-8") for file in files)
    return re.sub(r"(?m)^\s*'.*$", "", text)


@pytest.mark.parametrize("report_id", OPEN_XML)
def test_only_macro_workbooks_contain_vba(report_id: str) -> None:
    types = part(report_id, "[Content_Types].xml").decode("utf-8")
    names = parts(report_id)
    macros = report_id in MACRO_REPORTS
    assert (MACRO_MAIN in types, MAIN in types) == (macros, not macros)
    assert ("application/vnd.ms-office.vbaProject" in types) == macros
    assert [name for name in names if "vba" in name.lower()] == (
        ["xl/vbaProject.bin"] if macros else []
    )
    assert workbook_path(report_id).suffix == (".xlsm" if macros else ".xlsx")
    assert export_folder(report_id).exists() == macros


@pytest.mark.parametrize(("report_id", "procedure"), sorted(MACRO_REPORTS.items()))
def test_exported_text_is_the_source_inside_the_workbook(report_id: str, procedure: str) -> None:
    inside = vba_modules(part(report_id, "xl/vbaProject.bin"))
    files = {f.stem: f.read_bytes() for f in export_folder(report_id).glob("*.bas")}
    assert files
    for name, data in files.items():
        text = data.decode("utf-8")
        assert re.search(rf'^Attribute VB_Name = "{name}"\r?$', text, re.M)
        assert inside[name].split() == text.split()
    assert sum(f"Sub {procedure}" in text for text in inside.values()) == 1
    # Modules without an export, such as ThisWorkbook, must not hide code.
    for name in set(inside) - set(files):
        assert "Sub " not in inside[name], name
        assert "Function " not in inside[name], name


@pytest.mark.parametrize("report_id", sorted(MACRO_REPORTS))
def test_vba_stays_inside_the_workbook(report_id: str) -> None:
    """The macros are only evidence. They must be harmless if somebody opens the file."""
    forbidden = r"\b(Shell|CreateObject|GetObject|Declare|Kill|Open|FollowHyperlink|Auto_?Open)\b"
    for text in vba_modules(part(report_id, "xl/vbaProject.bin")).values():
        assert re.search(forbidden, text, re.I) is None
        assert "Workbook_Open" not in text


@pytest.mark.parametrize(
    ("packed", "plain"),
    [
        # Examples of MS-OVBA 3.2, so that the reader above is known to be right.
        (
            "0119B000616263646566676800696A6B6C6D6E6F70007172737475762E",
            b"abcdefghijklmnopqrstuv.",
        ),
        (
            "012FB000236161616263646582660070616768696A013808616B6C00306D6E6F7006710270041072"
            "73747576107778797A003C",
            b"#aaabcdefaaaaghijaaaaaklaaamnopqaaaaaaaaaaaarstuvwxyzaaa",
        ),
    ],
)
def test_the_reader_of_vba_follows_the_published_examples(packed: str, plain: bytes) -> None:
    assert decompress(bytes.fromhex(packed)) == plain


# --- the `.xls` workbook ------------------------------------------------------------------------


def test_roas_is_a_real_xls_file_without_vba() -> None:
    path = workbook_path("MKT-001")
    assert olefile.isOleFile(path)
    streams = XlsFile(path).streams
    assert "Workbook" in streams
    assert not any("VBA" in name.upper() for name in streams)


# --- nobody's identity --------------------------------------------------------------------------


@pytest.mark.parametrize("report_id", OPEN_XML)
def test_properties_name_no_person_and_no_folder(report_id: str) -> None:
    core = part(report_id, "docProps/core.xml").decode("utf-8")
    people = re.findall(r"<(?:dc:creator|cp:lastModifiedBy)>([^<]*)<", core)
    assert all(re.fullmatch(r"[\w-]*(analyst|demo|openpyxl|harness)[\w-]*", p) for p in people)
    for name in parts(report_id):
        if name.endswith((".xml", ".rels")):
            assert re.search(rb"/home/|C:\\Users", part(report_id, name)) is None, name


def test_dates_in_cells_are_dates() -> None:
    """Text that looks like a date would sort and group wrongly in the pivot."""
    cell = opened("TEL-003", values=True)["Data"]["A2"].value
    assert isinstance(cell, dt.datetime)
    assert isinstance(opened("TEL-001", values=True)["Data"]["C2"].value, int | float | Decimal)
