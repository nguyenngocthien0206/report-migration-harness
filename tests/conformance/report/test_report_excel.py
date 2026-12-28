"""The Excel files themselves, opened with openpyxl and LibreOffice (SPEC 40.2, 24 criterion 27).

Solved when: "the Excel report opens without errors, and its values equal the harness-computed
datasets". The expected values are those of `report_expected.py`; the files are read without the
binding.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
from office_support import (
    area,
    below,
    charts,
    converted,
    grids,
    needs_soffice,
    points,
    rows_of,
    trimmed,
)
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries
from report_expected import DEFAULT, EXPECTED, equal
from report_support import LANGUAGES, Rendered, on_disk, project_copy, render

JAN_DAY, FEB_DAY = dt.datetime(2026, 1, 31), dt.datetime(2026, 2, 28)
PAGES = {"en": ["Overview", "Details"], "vi": ["Tổng quan", "Chi tiết"]}
TOTAL = {"en": "Total", "vi": "Tổng cộng"}
LABELS = {
    "en": {"store": "Store", "revenue": "Revenue (VND)", "margin": "Revenue per cost"},
    "vi": {"store": "Cửa hàng", "revenue": "Doanh thu (VND)", "margin": "Doanh thu trên giá vốn"},
}
KPIS = {
    "en": {"total": "Total revenue (VND)", "margin": "Revenue per cost", "unsold": "Unsold"},
    "vi": {
        "total": "Tổng doanh thu (VND)",
        "margin": "Doanh thu trên giá vốn",
        "unsold": "Chưa bán",
    },
}
# Revenue, quantity and margin of January, of February and of both.
PIVOT: Mapping[str, list[Any]] = {
    "Cần Thơ": [None, None, None, None, 0, None, None, 0],
    "Hà Nội": [1000.5, 10, 1.6675, 400, 4, 2.5, 1400.5, 14, Fraction("1400.5") / 760],
    "Đà Nẵng": [-250.25, 3, -2.5025, None, None, None, -250.25, 3, -2.5025],
}
GRAND = [750.25, 13, Fraction("750.25") / 700, 400, 4, 2.5, 1150.25, 17, 1.3375]


@pytest.fixture(scope="module")
def rendered(tmp_path_factory: pytest.TempPathFactory) -> Rendered:
    folder = tmp_path_factory.mktemp("excel")
    root = project_copy(folder / "project")
    job, results = on_disk(root, DEFAULT)
    return render(root, "excel", folder / "out", job, results)


@pytest.fixture(params=LANGUAGES)
def language(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def file(rendered: Rendered, language: str) -> Path:
    return rendered.out / f"every_block.{language}.xlsx"


def assert_same(found: list[Any], wanted: list[Any]) -> None:
    assert len(found) == len(wanted), found
    wrong = [(f, w) for f, w in zip(found, wanted, strict=True) if not equal(f, w)]
    assert wrong == []


def test_there_is_one_workbook_per_language(rendered: Rendered) -> None:
    found = sorted(path.name for path in rendered.out.glob("*.xls*"))
    assert found == ["every_block.en.xlsx", "every_block.vi.xlsx"]


# --- the numbers ----------------------------------------------------------------------------------


def test_each_page_is_a_sheet_with_its_titles_and_parameters(file: Path, language: str) -> None:
    sheets = grids(file)
    assert list(sheets)[:2] == PAGES[language]
    for name in PAGES[language]:
        values = [value for row in sheets[name] for value in row]
        assert {"en": "Sample sales", "vi": "Doanh số mẫu"}[language] in values
        assert name in values
        assert 0 in values, "min_quantity"
        assert "2026-02-28" in values or FEB_DAY in values, "until"


def test_the_pivot_is_laid_out_as_the_reader_expects(file: Path, language: str) -> None:
    """Months from left to right, the total of a row at the right and that of a column below."""
    grid = grids(file)[PAGES[language][0]]
    for store, wanted in PIVOT.items():
        (row,) = rows_of(grid, store)
        assert_same(row[1:], wanted)
    (total,) = rows_of(grid, TOTAL[language])
    assert_same(total[1:], GRAND)


def test_the_pivot_names_its_months_and_its_values(file: Path, language: str) -> None:
    grid = grids(file)[PAGES[language][0]]
    at = next(number for number, row in enumerate(grid) if row[0] == "Cần Thơ")
    names = [grid[at - 1][column] for column in range(10)]
    label = LABELS[language]
    three = [label["revenue"], "quantity", label["margin"]]
    assert names == [label["store"], *three * 3]
    months = [value for value in grid[at - 2] if value is not None]
    dates = [value for value in months if isinstance(value, dt.datetime)]
    assert dates == [JAN_DAY, FEB_DAY], "real dates, so that Excel can group and sort them"
    assert months[-1] == TOTAL[language]


def test_the_kpis_stand_below_their_labels(file: Path, language: str) -> None:
    grid = [row[:3] for row in grids(file)[PAGES[language][0]]]
    labels = KPIS[language]
    assert equal(below(grid, labels["total"]), 1150.25)
    assert equal(below(grid, labels["margin"]), Fraction("1150.25") / 860)
    assert below(grid, labels["unsold"]) is None, "no row, so no number and no zero"


def test_the_table_has_every_row_and_no_other(file: Path, language: str) -> None:
    grid = grids(file)[PAGES[language][1]]
    header = [LABELS[language]["store"], "sold_on", "channel", "quantity"]
    at = next(number for number, row in enumerate(grid) if row[:4] == header)
    assert [trimmed(row) for row in grid[at + 1 : at + 6]] == [
        ["Hà Nội", JAN_DAY, "Cửa hàng", 10, 1000.5],
        ["Đà Nẵng", JAN_DAY, "Cửa hàng", 3, -250.25],
        ["Cần Thơ", FEB_DAY, None, 0],
        ["Hà Nội", FEB_DAY, "Trực tuyến", 4, 400],
        [],
    ]


def test_both_languages_show_the_same_numbers(rendered: Rendered) -> None:
    def numbers(language: str) -> list[list[Any]]:
        book = grids(rendered.out / f"every_block.{language}.xlsx")
        return [
            [value for row in grid for value in row if isinstance(value, int | float | dt.datetime)]
            for grid in book.values()
        ]

    assert numbers("vi") == numbers("en")
    assert sum(map(len, numbers("en"))) > 50


def test_the_words_of_one_language_do_not_stand_in_the_other(rendered: Rendered) -> None:
    for language, other in (("vi", "en"), ("en", "vi")):
        book = grids(rendered.out / f"every_block.{language}.xlsx")
        words = {value for grid in book.values() for row in grid for value in row}
        assert KPIS[language]["unsold"] in words
        assert KPIS[other]["unsold"] not in words


# --- what Excel needs to open the file ------------------------------------------------------------


def test_every_dataset_is_a_table_that_excel_accepts(file: Path, language: str) -> None:
    """Excel repairs a file whose table has no row, or whose header differs from its columns."""
    book = load_workbook(file)
    tables = {
        table.name: (sheet, table) for sheet in book.worksheets for table in sheet.tables.values()
    }
    assert len(tables) == 3, "sales, days and nothing"
    by_rows = {}
    for name, (sheet, table) in tables.items():
        assert re.fullmatch(r"[A-Za-z_\\][\w.\\]*", name) and len(name) < 256
        left, top, right, bottom = range_boundaries(table.ref)
        assert bottom > top, f"{name} has a header and nothing below it"
        header = [sheet.cell(top, column).value for column in range(left, right + 1)]
        assert header == [column.name for column in table.tableColumns]
        assert len({str(text).lower() for text in header}) == len(header)
        rows = list(sheet.iter_rows(top + 1, bottom, left, right, values_only=True))
        by_rows[name] = (header, [row for row in rows if any(v is not None for v in row)])
    assert sorted(len(rows) for _, rows in by_rows.values()) == [0, 3, 4]
    (sales,) = [(header, rows) for header, rows in by_rows.values() if len(rows) == 4]
    found = [dict(zip(sales[0], row, strict=True)) for row in sales[1]]
    label = LABELS[language]
    assert [row[label["store"]] for row in found] == ["Hà Nội", "Đà Nẵng", "Cần Thơ", "Hà Nội"]
    assert [row[label["revenue"]] for row in found] == [1000.5, -250.25, None, 400]
    assert [row["cost"] for row in found] == [600, 100, 0, 160]


def test_there_is_no_macro_no_formula_and_no_link(file: Path) -> None:
    with zipfile.ZipFile(file) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        types = archive.read("[Content_Types].xml").decode()
    assert not [n for n in names if re.search("vba|macro|externalLink|connections", n, re.I)]
    assert "macroEnabled" not in types
    cells = [c for s in load_workbook(file).worksheets for row in s.iter_rows() for c in row]
    assert [c.coordinate for c in cells if c.data_type in ("f", "e")] == []


def test_sheet_names_and_merged_cells_are_ones_that_excel_accepts(file: Path) -> None:
    book = load_workbook(file)
    names = [name.lower() for name in book.sheetnames]
    assert len(set(names)) == len(names)
    assert all(len(name) <= 31 and not re.search(r"[\\/*?:\[\]]", name) for name in names)
    for sheet in book.worksheets:
        taken: set[tuple[int, int]] = set()
        areas = [str(area) for area in sheet.merged_cells.ranges]
        for reference in [*areas, *(table.ref for table in sheet.tables.values())]:
            left, top, right, bottom = range_boundaries(reference)
            cells = {(r, c) for r in range(top, bottom + 1) for c in range(left, right + 1)}
            assert not taken & cells, f"{sheet.title}!{reference} overlaps another area"
            taken |= cells


# --- charts and formats ---------------------------------------------------------------------------

CHARTS = {
    "bar/col": "overview/by_day",
    "line": "details/line",
    "area": "details/area",
    "bar/bar": "details/bar",
    "pie": "details/share",
    "scatter": "details/points",
}


def test_every_chart_is_native_and_draws_the_right_numbers(file: Path) -> None:
    book = load_workbook(file)
    found = dict(charts(book))
    assert sorted(found) == sorted(CHARTS)
    for kind, path in CHARTS.items():
        wanted = [value for value in EXPECTED["default"][path].values() if value is not None]
        drawn = points(book, found[kind])
        assert_same(sorted(drawn), sorted(wanted))
        assert found[kind].title is not None, kind


def test_the_series_of_a_chart_are_its_days(file: Path) -> None:
    book = load_workbook(file)
    chart = dict(charts(book))["bar/col"]
    names = [area(book, series.tx.strRef.f)[0] for series in chart.ser]
    assert [str(name)[:10] for name in names] == ["2026-01-31", "2026-02-28"]


def test_numbers_have_the_format_of_the_spec(file: Path, language: str) -> None:
    sheet = load_workbook(file)[PAGES[language][0]]
    (row,) = [cells for cells in sheet.iter_rows() if cells[0].value == "Hà Nội"]
    assert [cell.number_format for cell in row[1:4]] == ["#,##0.00", "#,##0", "0.0000"]


def test_a_condition_marks_the_negative_revenue_only(file: Path, language: str) -> None:
    sheet = load_workbook(file)[PAGES[language][0]]
    (row,) = [cells for cells in sheet.iter_rows() if cells[0].value == "Đà Nẵng"]
    rules = {
        cell.coordinate: [
            (rule.operator, rule.formula)
            for area in sheet.conditional_formatting
            if cell.coordinate in area.cells
            for rule in area.rules
        ]
        for cell in row[1:4]
    }
    revenue, quantity, margin = rules.values()
    assert revenue == [("lessThan", ["0"])]
    assert (quantity, margin) == ([], [])


# --- another program opens it ---------------------------------------------------------------------


@needs_soffice
def test_libreoffice_opens_the_workbooks_and_the_numbers_stay(
    rendered: Rendered, tmp_path: Path
) -> None:
    """Solved when: "opens without errors". LibreOffice reads the file, computes and saves it."""
    files = [rendered.out / f"every_block.{language}.xlsx" for language in LANGUAGES]
    for before, after in zip(files, converted(files, tmp_path), strict=True):
        ours, theirs = grids(before), grids(after)
        assert list(ours) == list(theirs)
        for name, grid in ours.items():
            cells = [
                (at, column, value)
                for at, row in enumerate(grid)
                for column, value in enumerate(row)
                if value is not None
            ]
            assert cells, name
            for at, column, value in cells:
                other = theirs[name][at][column]
                assert equal(other, value), f"{name} row {at + 1}, column {column + 1}"
        book = load_workbook(after)
        assert len(list(charts(book))) == len(CHARTS), "no chart got lost"
