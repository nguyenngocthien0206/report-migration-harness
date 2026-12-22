"""`harness workbook recompute` checks pivots against the snapshot data (SPEC 6.4, 11.1 L3b).

Solved when (excel-logic-extraction): pivot recompute from snapshots equals the cached pivot values.

Each pivot is recomputed from the table its cache reads (formula columns from their saved values)
and compared with the cells of the sheet that shows it, at 15 significant digits (Excel's number
precision). A changed snapshot cell must give exit 1 and name the pivot cell that no longer
matches; a change outside the data a pivot reads changes nothing.
"""

from __future__ import annotations

import functools
import shutil
import zipfile
from pathlib import Path
from typing import Any

import openpyxl
import pytest
import workbook_fixtures
from workbook_support import (
    FILES,
    FOLDER,
    MACROS,
    PIVOTS,
    WORKBOOKS,
    cell_value,
    harness,
    needs_soffice,
    rewrite,
    set_cell,
    sheet_part,
)

scanned_run = workbook_fixtures.scanned_run
scanned = workbook_fixtures.scanned
extracted = workbook_fixtures.extracted

WITH_PIVOT = [pytest.param(report, id=report) for report in PIVOTS]
WITHOUT_PIVOT = [
    pytest.param(r, id=r, marks=[needs_soffice] if r == "MKT-001" else [])
    for r in FILES
    if r not in PIVOTS
]


@functools.cache
def numbers_shown(report: str) -> int:
    """Numeric cells on the sheet that shows the pivot: a floor of the cells compared."""
    sheet = openpyxl.load_workbook(WORKBOOKS / FILES[report])["Bao cao"]
    return sum(
        isinstance(cell.value, int | float) and not isinstance(cell.value, bool)
        for row in sheet.iter_rows()
        for cell in row
    )


def recompute(root: Path, target: str) -> tuple[int, Any]:
    done = harness(root, "workbook", "recompute", target)
    assert done.data is not None, f"no JSON (exit {done.code}): {done.text}"
    return done.code, done.data


def only_workbook(data: Any) -> dict[str, Any]:
    (workbook,) = data["workbooks"]
    return dict(workbook)


@pytest.mark.parametrize("report", WITH_PIVOT)
def test_recompute_of_a_migration_equals_the_cached_pivot(
    extracted: dict[str, Any], report: str
) -> None:
    code, data = recompute(extracted["root"], report)
    assert (code, data["ok"]) == (0, True), data
    workbook = only_workbook(data)
    assert workbook["file"] == f"{FOLDER}/{FILES[report]}"
    (pivot,) = workbook["pivots"]
    assert pivot["name"] == PIVOTS[report]
    assert pivot["mismatches"] == []
    assert pivot["compared"] >= numbers_shown(report) > 0


def test_recompute_of_ret_001_compares_every_value_cell(extracted: dict[str, Any]) -> None:
    """3 regions and the grand total, by 6 months times 2 values plus 2 totals: 4 x 14 cells."""
    _, data = recompute(extracted["root"], "RET-001")
    (pivot,) = only_workbook(data)["pivots"]
    assert pivot["compared"] == 56


@pytest.mark.parametrize("report", WITHOUT_PIVOT)
def test_recompute_without_pivots_has_nothing_to_compare(
    extracted: dict[str, Any], report: str
) -> None:
    code, data = recompute(extracted["root"], report)
    assert (code, data["ok"]) == (0, True), data
    assert [workbook["pivots"] for workbook in data["workbooks"]] == [[]]


@pytest.mark.parametrize("report", WITH_PIVOT)
def test_recompute_of_a_workbook_file(scanned: Path, report: str) -> None:
    code, data = recompute(scanned, str(scanned / FOLDER / FILES[report]))
    assert (code, data["ok"]) == (0, True), data
    (pivot,) = only_workbook(data)["pivots"]
    assert (pivot["name"], pivot["mismatches"]) == (PIVOTS[report], [])


# --- a changed snapshot no longer matches ---------------------------------------------------------


def changed_copy(
    report: str, sheet: str, cell: str, delta: int, target: Path
) -> tuple[float, Path]:
    """Copy a workbook with one numeric cell of a sheet raised by `delta`. Returns the old value."""
    source = WORKBOOKS / FILES[report]
    with zipfile.ZipFile(source) as package:
        part = sheet_part(package, sheet)
        old = float(cell_value(package.read(part), cell))
    new = old + delta
    text = str(int(new)) if new.is_integer() else repr(new)
    return old, rewrite(source, target / FILES[report], {part: set_cell(cell, text)})


def test_changed_snapshot_cell_is_named(scanned: Path, tmp_path: Path) -> None:
    """RET-001 `Data!D2` is the order count of DN in 2026-01, shown in `Bao cao!C6`."""
    shown = openpyxl.load_workbook(WORKBOOKS / FILES["RET-001"])["Bao cao"]
    data_sheet = openpyxl.load_workbook(WORKBOOKS / FILES["RET-001"])["Data"]
    assert (data_sheet["A2"].value, data_sheet["B2"].value) == ("2026-01", "DN")
    assert (shown["A6"].value, shown["B4"].value) == ("DN", "2026-01")
    old, copy = changed_copy("RET-001", "Data", "D2", 1000, tmp_path)
    assert shown["C6"].value == old

    code, data = recompute(scanned, str(copy))

    assert (code, data["ok"]) == (1, False)
    (pivot,) = only_workbook(data)["pivots"]
    found = {item["cell"]: (item["cached"], item["recomputed"]) for item in pivot["mismatches"]}
    assert found["Bao cao!C6"] == (old, old + 1000)
    # The month total and the grand totals of the order count move too; nothing else does.
    assert set(found) == {"Bao cao!C6", "Bao cao!C9", "Bao cao!O6", "Bao cao!O9"}


def test_change_in_the_deduplicated_copy_is_seen(scanned: Path, tmp_path: Path) -> None:
    """MKT-002 `pvtChannel` reads `VungKhongTrung` on sheet `Khong trung`, not `Data`."""
    _, copy = changed_copy("MKT-002", "Khong trung", "D2", 1000, tmp_path)

    code, data = recompute(scanned, str(copy))

    assert (code, data["ok"]) == (1, False)
    (pivot,) = only_workbook(data)["pivots"]
    assert pivot["mismatches"], "a changed revenue must change the pivot"
    assert all(item["cell"].startswith("Bao cao!") for item in pivot["mismatches"])
    assert any(item["recomputed"] - item["cached"] == 1000 for item in pivot["mismatches"])


def test_change_outside_the_pivot_source_changes_nothing(scanned: Path, tmp_path: Path) -> None:
    """MKT-002 `Data` holds the duplicates; the pivot never reads it."""
    _, copy = changed_copy("MKT-002", "Data", "D2", 1000, tmp_path)
    code, data = recompute(scanned, str(copy))
    assert (code, data["ok"]) == (0, True), data


def test_changed_page_filter_item_is_seen(scanned: Path, tmp_path: Path) -> None:
    """Showing the hidden GIFT category of RET-002 changes the totals of the cached pivot."""
    source = WORKBOOKS / FILES["RET-002"]
    with zipfile.ZipFile(source) as package:
        pivot_part = next(
            n for n in package.namelist() if n.startswith("xl/pivotTables/pivotTable")
        )
        xml = package.read(pivot_part)
    assert xml.count(b'<item h="1" ') == 1, "one hidden item, GIFT"
    copy = rewrite(
        source,
        tmp_path / FILES["RET-002"],
        {pivot_part: lambda x: x.replace(b'<item h="1" ', b"<item ")},
    )
    code, data = recompute(scanned, str(copy))
    assert (code, data["ok"]) == (1, False)
    (pivot,) = only_workbook(data)["pivots"]
    assert pivot["mismatches"]


@pytest.mark.parametrize("report", list(MACROS))
def test_recompute_never_needs_the_vba_exports(scanned: Path, tmp_path: Path, report: str) -> None:
    """Recompute reads cells; a macro workbook without its `.vba/` folder recomputes the same."""
    target = Path(shutil.copy(WORKBOOKS / FILES[report], tmp_path / FILES[report]))
    code, data = recompute(scanned, str(target))
    assert (code, data["ok"]) == (0, True), data


def test_a_pivot_that_is_not_recomputed_is_not_a_pass(scanned: Path, tmp_path: Path) -> None:
    """Shown as a share of the total, the RET-001 values are skipped: exit 1 with the reason."""
    source = WORKBOOKS / FILES["RET-001"]
    with zipfile.ZipFile(source) as package:
        pivot_part = next(
            n for n in package.namelist() if n.startswith("xl/pivotTables/pivotTable")
        )
        assert b"<dataField " in package.read(pivot_part)
    copy = rewrite(
        source,
        tmp_path / FILES["RET-001"],
        {
            pivot_part: lambda x: x.replace(
                b"<dataField ", b'<dataField showDataAs="percentOfTotal" '
            )
        },
    )
    code, data = recompute(scanned, str(copy))
    assert (code, data["ok"]) == (1, False)
    (pivot,) = only_workbook(data)["pivots"]
    assert (pivot["compared"], pivot["mismatches"]) == (0, [])
    assert "percent_of_total" in pivot["skipped"] or "percentOfTotal" in pivot["skipped"]
