"""Nothing that an old workbook shows may stay out of the comparison without a word (V14, Q-130)."""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from harness.core.artifacts.migration import ReportParity
from harness.core.report.coverage import column_letters, split_address, uncovered
from harness.core.report.parity import compare, pivot_cells
from harness.core.verify.report import _bindings, _Workbooks
from harness.core.verify.steps import StepResult
from harness.core.workbook.recompute import Shown
from harness.errors import CheckFailedError

BOOK = "inventory/sources/workbooks/Mau.xlsx"


def entry(**changes: Any) -> ReportParity:
    given: dict[str, Any] = {
        "name": "one",
        "report": "rpt.retail.sample",
        "block": "main/one",
        "workbook": BOOK,
        "pivot": "pvtSales",
        "keys": {"Store": "store"},
        "values": {"Revenue": "revenue"},
        **changes,
    }
    return ReportParity.model_validate({key: v for key, v in given.items() if v is not None})


def ranged(area: str = "A1:C4", sheet: str = "Data", **changes: Any) -> ReportParity:
    return entry(pivot=None, range={"sheet": sheet, "area": area}, **changes)


def pivot(name: str = "pvtSales", sheet: str = "Bao cao", source: str = "tblData") -> Any:
    return {
        "name": name,
        "sheet": sheet,
        "cache_source": source,
        "rows": ["Store"],
        "columns": [],
        "values": [{"field": "Revenue", "aggregation": "sum"}],
    }


def bundle(**parts: Any) -> dict[str, Any]:
    return {
        "file": {"path": BOOK, "sha256": "0" * 64},
        "sheets": [
            {
                "name": "Data",
                "used_range": "A1:C4",
                "tables": [{"name": "tblData", "range": "A1:C4"}],
                "named_ranges": [{"name": "Vung", "refers_to": "'Data'!$A$1:$C$4"}],
            },
            {"name": "Khac", "used_range": "A1:C4", "tables": [], "named_ranges": []},
        ],
        **parts,
    }


# --- pivots ---------------------------------------------------------------------------------------


def test_two_pivots_of_one_name_need_their_sheets() -> None:
    copied = bundle(pivots=[pivot(sheet="Bao cao"), pivot(sheet="Bao cao (2)")])
    assert len(list(uncovered(copied, [entry()]))) == 2, "one entry without a sheet fits neither"
    (found,) = uncovered(copied, [entry(sheet="Bao cao")])
    assert "Bao cao (2)" in found
    both = [entry(sheet="Bao cao"), entry(name="two", sheet="Bao cao (2)")]
    assert list(uncovered(copied, both)) == []


def test_a_field_that_a_pivot_shows_twice_is_refused() -> None:
    """The sum and the count of one field would share a place, and one would never be compared."""
    shown = [Shown({"Store": "HN"}, "Revenue", "B2", 999, None)]
    assert len(pivot_cells(entry(), shown)) == 1
    with pytest.raises(CheckFailedError, match="more than once"):
        pivot_cells(entry(), [*shown, Shown({"Store": "HN"}, "Revenue", "C2", 100, None)])


def test_a_new_row_without_a_number_is_a_difference() -> None:
    old: dict[Any, Any] = {((("store", "HN"),), "revenue"): 5}
    new: dict[Any, Any] = old | {((("store", "DN"),), "revenue"): None}
    for item in (entry(), ranged()):
        (found,) = compare(item, old, new, {}).differences
        assert "store=DN" in str(found)


# --- formula columns ------------------------------------------------------------------------------


@pytest.mark.parametrize("source", ["tblData", "Vung", "'Data'!$A$1:$C$4", "Data!A1:C4"])
def test_a_pivot_covers_the_formulas_of_its_own_sheet_only(source: str) -> None:
    formulas = [
        {"sheet": sheet, "added_column": "Revenue", "pattern": "=x"} for sheet in ("Data", "Khac")
    ]
    book = bundle(pivots=[pivot(source=source)], formulas=formulas)
    (found,) = uncovered(book, [entry()])
    assert "`Revenue` on `Khac`" in found


# --- charts and ranges ----------------------------------------------------------------------------

HEADER = {1: "Store", 2: "Active", 3: "Rate"}


def header(item: ReportParity) -> Mapping[int, str]:
    return HEADER


@pytest.mark.parametrize(
    ("drawn", "values", "covered"),
    [
        ("'Data'!$C$2:$C$4", {"Rate": "rate"}, True),
        ("'Data'!$C$2:$C$4", {"Active": "active"}, False),
        ("'Data'!$B$2:$C$4", {"Active": "active"}, False),
        ("'Data'!$B$2:$C$4", {"Active": "active", "Rate": "rate"}, True),
        ("'Khac'!$C$2:$C$4", {"Rate": "rate"}, False),
        ("something else", {"Rate": "rate"}, False),
    ],
)
def test_the_column_that_a_chart_draws_is_compared(
    drawn: str, values: dict[str, str], covered: bool
) -> None:
    book = bundle(charts=[{"title": "Tỷ lệ", "series_from": drawn}])
    found = list(uncovered(book, [ranged(values=values)], header))
    assert (found == []) is covered, found


def test_an_address_is_read_with_its_sheet() -> None:
    assert split_address("'Bao ''cao'''!$B$2:$AA$10") == ("Bao 'cao'", (2, 2, 27, 10))
    assert split_address("Data!C3") == ("Data", (3, 3, 3, 3))
    assert split_address("tblData") == (None, None)


NOTE = {"Note": "A remark of the analyst"}


class Reader:
    """A sheet of four rows; the last one is below a range that ends at row 3."""

    ROWS = (("Store", "Note", "Revenue"), ("HN", "x", 5), ("DN", "x", 6), ("HCM", "x", 7))

    def __init__(self, last: tuple[Any, ...] | None = None) -> None:
        self.rows = [*self.ROWS[:3], last or self.ROWS[3]]

    def values(self, ref: str, sheet: str, area: str) -> list[list[Any]]:
        _, found = split_address(area)
        assert found is not None
        return [list(row[found[0] - 1 : found[2]]) for row in self.rows[found[1] - 1 : found[3]]]


def workbooks(entries: list[ReportParity], reader: Reader) -> _Workbooks:
    made = object.__new__(_Workbooks)
    made.entries, made.bundles, made.reader = entries, [bundle()], reader
    return made


def test_a_range_that_stops_too_early_is_refused() -> None:
    """A shorter `area` would hide a row that the new report lost."""
    short = ranged("A1:C3", omitted=NOTE)
    with pytest.raises(CheckFailedError, match="row 4"):
        workbooks([short], Reader()).cells(short, frozenset())
    whole = ranged("A1:C4", omitted=NOTE)
    assert len(workbooks([whole], Reader()).cells(whole, frozenset())) == 3


def test_a_note_below_a_range_or_another_entry_there_is_fine() -> None:
    short = ranged("A1:C3", omitted=NOTE)
    assert workbooks([short], Reader(("Nguồn: kế toán", None, None))).cells(short, frozenset())
    rest = ranged("A4:C4", name="rest")
    assert workbooks([short, rest], Reader()).cells(short, frozenset())


@pytest.mark.parametrize("area", ["A1:C4", "A1:B4"])
def test_a_named_column_that_nobody_compares_is_refused(area: str) -> None:
    """Also one that a narrower `area` leaves out. A reason in `omitted` is the only way."""
    values = {"Note": "note"} if area == "A1:B4" else {"Revenue": "revenue"}
    lost = "Revenue" if area == "A1:B4" else "Note"
    silent = ranged(area, values=values)
    with pytest.raises(CheckFailedError, match=f"nobody compares the column `{lost}`"):
        workbooks([silent], Reader()).cells(silent, frozenset())
    said = ranged(area, values=values, omitted={lost: "It is on another report"})
    assert len(workbooks([said], Reader()).cells(said, frozenset())) == 3


def test_a_column_may_be_compared_by_another_entry_of_the_sheet() -> None:
    first, second = ranged(), ranged(name="two", values={"Note": "note"})
    assert workbooks([first, second], Reader()).cells(first, frozenset())
    elsewhere = ranged(name="two", sheet="Khac", values={"Note": "note"})
    with pytest.raises(CheckFailedError, match="Note"):
        workbooks([first, elsewhere], Reader()).cells(first, frozenset())


def test_an_omitted_column_must_be_there_and_not_be_compared() -> None:
    stale = ranged(omitted={**NOTE, "Gone": "It was there"})
    with pytest.raises(CheckFailedError, match="`omitted` names `Gone`"):
        workbooks([stale], Reader()).cells(stale, frozenset())
    with pytest.raises(ValidationError, match="is compared"):
        ranged(omitted={"Revenue": "Why not"})
    with pytest.raises(ValidationError, match="belongs to a `range`"):
        entry(omitted=NOTE)


@pytest.mark.parametrize(("number", "letters"), [(1, "A"), (26, "Z"), (27, "AA"), (703, "AAA")])
def test_a_column_number_has_letters(number: int, letters: str) -> None:
    assert column_letters(number) == letters
    assert split_address(f"{letters}1") == (None, (number, 1, number, 1))


# --- the manifest and the bindings ----------------------------------------------------------------


@pytest.mark.parametrize("changes", [{"gating": False}, {"pivot": None, "sheet": "Bao cao"}])
def test_an_entry_that_says_too_little_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        entry(**changes) if "gating" in changes else ranged(sheet="Data").model_validate(
            ranged().model_dump(exclude_none=True) | {"sheet": "Bao cao"}
        )


def test_a_comparison_that_does_not_gate_says_why() -> None:
    assert entry(gating=False, reason="Saved before the last load").reason


@pytest.mark.parametrize(
    ("names", "problems"),
    [
        (["excel", "evidence"], 0),
        (["excel"], 1),
        (["excel", "excel"], 1),
        (["excel", "lightdash"], 1),
    ],
)
def test_v14_needs_two_report_bindings(names: list[str], problems: int) -> None:
    step = StepResult("V14")
    config: Any = SimpleNamespace(bindings=SimpleNamespace(report=SimpleNamespace(default=names)))
    full = [name for name in ("excel", "evidence") if name in names]
    assert _bindings(step, config) == full
    assert [item.rule for item in step.findings] == ["V14/binding"] * problems
