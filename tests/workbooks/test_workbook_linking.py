"""`harness inventory scan --workbooks <folder>` links workbooks to export objects (SPEC 6.1).

Solved when (excel-logic-extraction): all 8 workbooks are linked to their export objects.

Methods (SPEC 6.1): `query_text` when a connection or Power Query text names the object (1.0),
`sheet_name` when a sheet is named like the object (0.9), `column_set_match` when the pasted
columns overlap the result set above 0.8 (the share, 2 decimals). No demo sheet is named like an
object, and only TEL-003 has a query, so the others link by their columns.

`modified_on` comes from the workbook's own properties (`docProps/core.xml`), never from the file
system, whose times depend on the checkout. The demo workbooks were saved on 2026-07-03.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl
import pytest
import workbook_fixtures
from workbook_support import (
    FILES,
    FOLDER,
    HAS_SOFFICE,
    MACROS,
    NEVER_USED,
    NO_SOFFICE,
    OBJECTS,
    SAVED_ON,
    WORKBOOKS,
    Done,
    base_project,
    encrypted_ooxml,
    entries,
    harness,
    inventory,
    report_ids,
    rewrite,
    scan,
    set_saved_on,
    xlsb_package,
)

from harness.core.oracle import file_digest

scanned_run = workbook_fixtures.scanned_run
scanned = workbook_fixtures.scanned

METHODS = {report: "column_set_match" for report in FILES} | {"TEL-003": "query_text"}


def objects(root: Path) -> dict[str, Any]:
    return {entry["object"]: entry for entry in inventory(root)["objects"]}


def test_workbooks_are_a_sorted_list(scanned: Path) -> None:
    found = inventory(scanned)["workbooks"]
    assert isinstance(found, list)
    files = [entry["file"] for entry in found]
    assert files == sorted(files)
    assert sorted(files) == sorted(f"{FOLDER}/{name}" for name in FILES.values())
    for entry in found:
        assert set(entry) == {
            "file", "sha256", "format", "modified_on", "vba_detected", "logic_items", "links",
        }  # fmt: skip


@pytest.mark.parametrize("report", report_ids(xls=False))
def test_entry_describes_the_file(scanned: Path, report: str) -> None:
    name = FILES[report]
    entry = entries(scanned)[name]
    assert entry["sha256"] == file_digest(WORKBOOKS / name)
    assert entry["format"] == name.rpartition(".")[2]
    assert entry["vba_detected"] is (report in MACROS)
    if not name.endswith(".xls"):
        assert str(entry["modified_on"]) == SAVED_ON
    assert isinstance(entry["logic_items"], int) and entry["logic_items"] >= 0


@pytest.mark.parametrize("report", report_ids())
def test_all_8_workbooks_are_linked_to_their_export_objects(scanned: Path, report: str) -> None:
    links = entries(scanned)[FILES[report]]["links"]
    assert {link["object"] for link in links} == {OBJECTS[report]}, links
    best = max(links, key=lambda link: link["confidence"])
    assert best["method"] == METHODS[report]
    if METHODS[report] == "query_text":
        assert best["confidence"] == 1.0
    else:
        assert 0.8 < best["confidence"] <= 1
        assert round(best["confidence"], 2) == best["confidence"]


@pytest.mark.parametrize("report", [r for r in FILES if r not in ("TEL-002",)])
def test_workbooks_with_logic_count_their_items(scanned: Path, report: str) -> None:
    """Formulas, pivots, a query or VBA: every one of these workbooks has logic."""
    if report == "MKT-001" and not HAS_SOFFICE:
        pytest.skip(NO_SOFFICE)
    assert entries(scanned)[FILES[report]]["logic_items"] > 0


def test_object_complexity_sums_the_items_of_its_workbooks(scanned: Path) -> None:
    found = objects(scanned)
    totals: dict[str, int] = {}
    for entry in inventory(scanned)["workbooks"]:
        for name in {link["object"] for link in entry["links"]}:
            totals[name] = totals.get(name, 0) + entry["logic_items"]
    for name, item in found.items():
        assert item["complexity"]["workbook_logic_items"] == totals.get(name, 0), name


def test_summary_of_the_scan(scanned_run: tuple[Path, Done]) -> None:
    _, done = scanned_run
    summary = done.ok()["workbooks"]
    if HAS_SOFFICE:
        assert summary == {"scanned": 8, "linked": 8, "unlinked": []}
    else:
        assert summary == {"scanned": 8, "linked": 7, "unlinked": [f"{FOLDER}/ROAS.xls"]}


def test_retire_reasons_no_longer_say_workbooks_were_not_looked_at(scanned: Path) -> None:
    found = objects(scanned)
    for name in NEVER_USED:
        assert found[name]["recommendation"] == "retire", name
        assert "not scanned" not in found[name]["reason"].casefold(), found[name]["reason"]


def test_without_the_option_workbooks_stay_not_scanned(tmp_path: Path) -> None:
    root = base_project(tmp_path / "project")
    harness(root, "inventory", "scan", "--source", "sqlserver").ok()
    assert inventory(root)["workbooks"] == "not_scanned"


# --- a workbook in use keeps a never-used object (SPEC 6.1 `retire`) ------------------------------


def named_like_an_object(folder: Path, saved_on: str) -> None:
    """A workbook with a sheet named like a never-used view, saved on a given day."""
    folder.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()
    sheet = workbook.worksheets[0]
    sheet.title = "vw_ExportPlanMix_TEST"
    sheet.append(["GhiChu"])
    sheet.append(["synthetic note"])
    draft = folder / "draft.xlsx"
    workbook.save(draft)
    target = folder / "Co cau goi cuoc.xlsx"
    rewrite(draft, target, {"docProps/core.xml": set_saved_on(saved_on)})
    draft.unlink()
    stamp = datetime.fromisoformat(f"{saved_on}T09:00:00").timestamp()
    os.utime(target, (stamp, stamp))  # the file system agrees with the properties


@pytest.mark.parametrize(
    ("saved_on", "retired"),
    [
        pytest.param("2026-07-01", False, id="saved-in-180-days"),
        pytest.param("2020-01-01", True, id="old"),
    ],
)
def test_retire_needs_no_workbook_modified_in_180_days(
    tmp_path: Path, saved_on: str, retired: bool
) -> None:
    """The usage of the demo ends on 2026-07-03; a workbook saved two days before is in use."""
    root = base_project(tmp_path / "project", workbooks=False)
    named_like_an_object(root / "drops", saved_on)
    scan(root, "drops").ok()
    (entry,) = inventory(root)["workbooks"]
    assert entry["links"] == [
        {"object": "BssDB.dbo.vw_ExportPlanMix_TEST", "method": "sheet_name", "confidence": 0.9}
    ]
    assert str(entry["modified_on"]) == saved_on
    advice = objects(root)["BssDB.dbo.vw_ExportPlanMix_TEST"]["recommendation"]
    assert (advice == "retire") is retired


# --- odd files in the folder ----------------------------------------------------------------------


def test_odd_files_are_warned_about_and_skipped(tmp_path: Path) -> None:
    """`.xlsb` and password-protected files are skipped; `.xls` without LibreOffice is unlinked."""
    root = base_project(tmp_path / "project", workbooks=False)
    drops = root / "drops"
    drops.mkdir()
    shutil.copy(WORKBOOKS / FILES["RET-001"], drops)
    shutil.copy(WORKBOOKS / "ROAS.xls", drops)
    xlsb_package(drops / "Ban nhap.xlsb")
    encrypted_ooxml(drops / "Bi mat.xlsx")

    done = scan(root, "drops", env={"PATH": ""})

    done.ok()
    found = {Path(entry["file"]).name: entry for entry in inventory(root)["workbooks"]}
    assert set(found) == {FILES["RET-001"], "ROAS.xls"}
    assert found["ROAS.xls"]["links"] == []
    assert found["ROAS.xls"]["format"] == "xls"
    warnings = " ".join(inventory(root)["warnings"])
    assert "Ban nhap.xlsb" in warnings
    assert "Bi mat.xlsx" in warnings
    assert "soffice" in warnings
    assert done.data["workbooks"]["unlinked"] == ["drops/ROAS.xls"]


def test_a_workbook_without_a_save_date_keeps_its_object(tmp_path: Path) -> None:
    """Without a save date nothing proves the workbook unused for 180 days (SPEC 6.1)."""
    root = base_project(tmp_path / "project", workbooks=False)
    named_like_an_object(root / "drops", "2020-01-01")
    target = root / "drops" / "Co cau goi cuoc.xlsx"
    (root / "undated").mkdir()
    undated = rewrite(
        target,
        root / "undated" / target.name,
        {
            "docProps/core.xml": lambda xml: re.sub(
                rb"<dcterms:modified[^>]*>[^<]*</dcterms:modified>", b"", xml
            )
        },
    )
    shutil.rmtree(root / "drops")
    scan(root, str(undated.parent.relative_to(root))).ok()
    (entry,) = inventory(root)["workbooks"]
    assert entry["modified_on"] is None
    found = objects(root)["BssDB.dbo.vw_ExportPlanMix_TEST"]
    assert found["recommendation"] == "migrate"
    assert target.name in found["reason"]
