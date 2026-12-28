"""The comparison of an old workbook with a block of the new report (`report-layer`, Q-130).

The numbers are written by hand. `tests/conformance/verify/test_v14.py` runs the same rules through
`harness verify` with the real workbooks of the demo.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pytest

from harness.core.artifacts.migration import ReportParity
from harness.core.report.coverage import uncovered
from harness.core.report.models import Place, View
from harness.core.report.parity import (
    Address,
    compare,
    pivot_cells,
    range_cells,
    report_cells,
)
from harness.core.workbook.recompute import Shown
from harness.errors import CheckFailedError

BOOK = "inventory/sources/workbooks/Doanh so mau.xlsx"
DAY = "2026-01-31"


def entry(**changes: Any) -> ReportParity:
    given: dict[str, Any] = {
        "name": "by_store",
        "report": "rpt.retail.sample",
        "block": "main/by_store",
        "workbook": BOOK,
        "pivot": "pvtSales",
        "keys": {"Store": "store", "Day": "sold_on"},
        "values": {"Revenue": "revenue"},
        **changes,
    }
    return ReportParity.model_validate({key: v for key, v in given.items() if v is not None})


def ranged(**changes: Any) -> ReportParity:
    given = {"pivot": None, "range": {"sheet": "Data", "area": "A1:D4"}, "keys": {"Store": "store"}}
    return entry(**given | changes)


def at(**keys: str) -> Place:
    return tuple(sorted(keys.items()))


def cell(value: Any, name: str = "revenue", **keys: str) -> dict[Address, Any]:
    return {(at(**keys), name): value}


HANOI = {"store": "Hà Nội", "sold_on": DAY}
DANANG = {"store": "Đà Nẵng", "sold_on": DAY}


# --- the comparison -------------------------------------------------------------------------------


def test_equal_numbers_give_no_difference() -> None:
    old = cell(1000.5, **HANOI) | cell(-250.25, **DANANG)
    new = cell(Decimal("1000.500000"), **HANOI) | cell(Decimal("-250.25"), **DANANG)
    found = compare(entry(), old, new, {})
    assert (found.compared, found.differences) == (2, [])


def test_the_15_digits_of_excel_are_compared() -> None:
    exact = Decimal("277587496.363636363636")
    assert (
        compare(entry(), cell(277587496.363636, **HANOI), cell(exact, **HANOI), {}).differences
        == []
    )
    assert compare(entry(), cell(277587496.36, **HANOI), cell(exact, **HANOI), {}).differences


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (cell(5, **HANOI), cell(6, **HANOI)),
        (cell(5, **HANOI), {}),  # a row that the new report lost
        ({}, cell(5, **HANOI)),  # a row that only the new report has
        ({}, cell(0, **HANOI)),  # also when its number is zero and every total stays right
        (cell(0, **HANOI), {}),
        (cell(5, **HANOI), cell(None, **HANOI)),
        (cell(None, **HANOI), cell(5, **HANOI)),
        (cell(None, **HANOI), cell(0, **HANOI)),  # empty is not zero
        (cell(5, **HANOI), cell(-5, **HANOI)),
        (cell(5, store="Hà Nội"), {}),  # a total that people read
    ],
)
def test_a_difference_counts_on_both_sides(
    old: dict[Address, Any], new: dict[Address, Any]
) -> None:
    found = compare(entry(), old, new, {})
    assert (found.compared, len(found.differences)) == (1, 1)


def test_a_total_that_only_the_new_report_shows_is_allowed() -> None:
    new = cell(5, **HANOI) | cell(5, store="Hà Nội") | cell(5)
    found = compare(entry(), cell(5, **HANOI), new, {})
    assert (found.compared, found.differences) == (1, [])


def test_a_row_that_people_saw_without_a_number_is_a_row() -> None:
    """Return on ad spend is empty without spend; the campaign still has its line."""
    entry_of_a_range = ranged()
    old, _ = range_cells(entry_of_a_range, [["Store", "Revenue"], ["Hà Nội", 5], ["Đà Nẵng", None]])
    there = cell(5, store="Hà Nội") | cell(None, store="Đà Nẵng")
    assert compare(entry_of_a_range, old, there, {}).differences == []
    assert len(compare(entry_of_a_range, old, cell(5, store="Hà Nội"), {}).differences) == 1


def test_only_the_tolerance_of_the_column_is_used() -> None:
    old, new = cell(100, **HANOI), cell(Decimal("100.4"), **HANOI)
    half = {"revenue": (Decimal("0.5"), Decimal(0))}
    assert compare(entry(), old, new, half).differences == []
    assert compare(entry(), old, new, {"revenue": (Decimal(0), Decimal("0.004"))}).differences == []
    assert compare(entry(), old, new, {"revenue": (Decimal("0.3"), Decimal(0))}).differences
    assert compare(entry(), old, new, {"quantity": half["revenue"]}).differences


# --- the old workbook -----------------------------------------------------------------------------


def saved(value: Any, field: str = "Revenue", **keys: str) -> Shown:
    return Shown(keys, field, "B2", value, None)


def test_a_pivot_is_read_under_the_names_of_the_report() -> None:
    """The saved value counts, and a day of a pivot has no midnight."""
    shown = [saved(5, Store="Hà Nội", Day=f"{DAY}T00:00:00"), saved(7, Store="Hà Nội")]
    assert pivot_cells(entry(), shown) == cell(5, **HANOI) | cell(7, store="Hà Nội")


def test_an_empty_cell_of_a_pivot_may_have_no_row() -> None:
    """A pivot has a cell for each day and channel, also where nobody recharged."""
    shown = [saved(5, Store="Hà Nội", Day=DAY), saved(None, Store="Đà Nẵng", Day=DAY)]
    old = pivot_cells(entry(), shown)
    same = cell(5, **HANOI)
    assert compare(entry(), old, same, {}).differences == []
    assert compare(entry(), old, same | cell(None, **DANANG), {}).differences == []


@pytest.mark.parametrize("value", [7, 0])
def test_a_value_where_the_pivot_is_empty_is_a_difference(value: int) -> None:
    shown = [saved(5, Store="Hà Nội", Day=DAY), saved(None, Store="Đà Nẵng", Day=DAY)]
    new = cell(5, **HANOI) | cell(value, **DANANG)
    (found,) = compare(entry(), pivot_cells(entry(), shown), new, {}).differences
    assert found.address == (at(**DANANG), "revenue")


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"keys": {"Store": "store"}}, "Day"),
        ({"keys": {"Store": "store", "Day": "sold_on", "Town": "town"}}, "Town"),
        ({"values": {"Quantity": "quantity"}}, "Revenue"),
        ({"values": {"Revenue": "revenue", "Quantity": "quantity"}}, "Quantity"),
    ],
)
def test_an_entry_names_every_field_of_the_pivot(changes: dict[str, Any], named: str) -> None:
    with pytest.raises(CheckFailedError, match=named):
        pivot_cells(entry(**changes), [saved(5, Store="Hà Nội", Day=DAY)])


SHEET: list[list[Any]] = [
    ["Store", "Revenue", "Note", "Day"],
    ["Hà Nội", 5, "x", dt.datetime(2026, 1, 31)],
    [None, None, None, None],
    ["Đà Nẵng", None, None, dt.datetime(2026, 1, 31)],
]


def test_a_range_is_read_by_its_first_row() -> None:
    found, left = range_cells(ranged(keys={"Store": "store", "Day": "sold_on"}), SHEET)
    assert found == cell(5, **HANOI) | cell(None, **DANANG)
    assert left == ["Note"]


def test_an_empty_heading_does_not_move_the_columns_after_it() -> None:
    rows: list[list[Any]] = [["Store", None, "Revenue", "Note"], ["Hà Nội", 1, 5, "x"]]
    found, left = range_cells(ranged(), rows)
    assert found == cell(5, store="Hà Nội")
    assert left == ["Note"]


def test_a_range_without_a_mapped_column_is_refused() -> None:
    with pytest.raises(CheckFailedError, match="Turnover"):
        range_cells(ranged(values={"Turnover": "turnover"}), SHEET)
    with pytest.raises(CheckFailedError):
        range_cells(ranged(), [])


def test_two_rows_of_a_range_with_one_key_are_refused() -> None:
    with pytest.raises(CheckFailedError, match="Hà Nội"):
        range_cells(ranged(), [["Store", "Revenue"], ["Hà Nội", 5], ["Hà Nội", 5]])


# --- the block of the new report ------------------------------------------------------------------


def pivot(*cells: dict[Address, Any]) -> View:
    joined = {address: value for part in cells for address, value in part.items()}
    fields = ("revenue", "quantity")
    return View("main/by_store", "pivot", fields, ("store", "title"), ("sold_on",), cells=joined)


def test_a_key_that_the_workbook_did_not_have_may_go_away() -> None:
    """The report shows the name of the store next to its code."""
    view = pivot(cell(5, title="Cửa hàng mẫu", **HANOI), cell(1, "quantity", title="a", **HANOI))
    assert report_cells(entry(), view) == cell(5, **HANOI)


def test_a_block_that_is_finer_than_the_workbook_is_refused() -> None:
    view = pivot(cell(5, title="a", **HANOI), cell(6, title="b", **HANOI))
    with pytest.raises(CheckFailedError, match="Hà Nội"):
        report_cells(entry(), view)


@pytest.mark.parametrize("change", [{"keys": {"Day": "day"}}, {"values": {"Revenue": "money"}}])
def test_a_block_without_a_mapped_field_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(CheckFailedError, match=r"day|money"):
        report_cells(entry(**change), pivot(cell(5, title="a", **HANOI)))


def table(*rows: tuple[str, Any]) -> View:
    cells: dict[Address, Any] = {}
    for number, (store, revenue) in enumerate(rows, 1):
        where = at(**{"#": str(number)})
        cells |= {(where, "store"): store, (where, "revenue"): revenue}
    return View("main/by_store", "table", ("store", "revenue"), cells=cells)


def test_a_table_is_read_by_its_key_columns() -> None:
    found = report_cells(ranged(), table(("Hà Nội", 5), ("Đà Nẵng", None)))
    assert found == cell(5, store="Hà Nội") | cell(None, store="Đà Nẵng")


def test_a_table_with_two_rows_for_one_key_is_refused() -> None:
    with pytest.raises(CheckFailedError, match="Hà Nội"):
        report_cells(ranged(), table(("Hà Nội", 5), ("Hà Nội", 5)))


# --- what nobody compares -------------------------------------------------------------------------


def bundle() -> dict[str, Any]:
    return {
        "file": {"path": BOOK, "sha256": "0" * 64},
        "sheets": [
            {"name": "Data", "used_range": "A1:D4", "tables": [{"name": "tblData"}]},
            {"name": "Bao cao", "used_range": "A1:D9"},
        ],
        "pivots": [
            {
                "name": "pvtSales",
                "sheet": "Bao cao",
                "cache_source": "tblData",
                "rows": ["Store"],
                "columns": ["Day"],
                "values": [{"field": "Revenue"}],
            }
        ],
        "formulas": [
            {"sheet": "Data", "added_column": "Revenue", "pattern": "=a"},
            {"sheet": "Data", "added_column": "Margin", "pattern": "=b"},
        ],
        "charts": [{"title": "Doanh số", "series_from": "pvtSales"}],
    }


def test_a_workbook_without_an_entry_is_named() -> None:
    (found,) = uncovered(bundle(), [])
    assert BOOK in found
    (found,) = uncovered(bundle(), [entry(workbook="inventory/sources/workbooks/Khac.xlsx")])
    assert BOOK in found


def test_a_formula_column_that_no_compared_pivot_reads_is_named() -> None:
    (found,) = uncovered(bundle(), [entry()])
    assert "Margin" in found
    margin = ranged(name="margin", values={"Margin": "margin"})
    assert list(uncovered(bundle(), [entry(), margin])) == []


def test_the_same_column_on_another_sheet_does_not_cover_it() -> None:
    other = ranged(values={"Margin": "margin"}, range={"sheet": "Khac", "area": "A1:B2"})
    assert any("Margin" in text for text in uncovered(bundle(), [entry(), other]))


def test_a_pivot_that_no_entry_names_is_named() -> None:
    both = {"Margin": "margin", "Revenue": "revenue"}
    found = list(uncovered(bundle(), [ranged(values=both)]))
    assert any("pvtSales" in text for text in found)
