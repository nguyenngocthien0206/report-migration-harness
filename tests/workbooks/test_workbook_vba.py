"""VBA is detected in the original file and read only from exported text (SPEC 5.4.1, D-049).

Solved when (excel-logic-extraction): a workbook whose VBA cannot be ruled out is reported as
containing VBA.

The odd files are built here from bytes. Nothing reads, decompresses or runs the code of a VBA
project; `read_export` reads the text that a person exported from the VBA editor.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from workbook_support import (
    FILES,
    FOLDER,
    VBA_RELATION,
    VBA_TYPE,
    WORKBOOKS,
    clean_xlsx,
    harness,
    insert_before,
    load,
    scanned_project,
    with_parts,
)

from estate.workbooks.cfb import Tree, compound_file


def detect(path: Path) -> bool:
    from harness.extractors.excel_workbook.vba import detect_vba

    return detect_vba(path)


@pytest.fixture
def clean(tmp_path: Path) -> Path:
    return clean_xlsx(tmp_path / "clean.xlsx")


def test_clean_xlsx_has_no_vba(clean: Path) -> None:
    assert detect(clean) is False


def test_roas_xls_has_no_vba() -> None:
    assert detect(WORKBOOKS / "ROAS.xls") is False


@pytest.mark.parametrize("report", ["RET-003", "MKT-002"])
def test_macro_workbooks_have_vba(report: str) -> None:
    assert detect(WORKBOOKS / FILES[report]) is True


def test_corrupt_vba_project_part_is_vba(clean: Path, tmp_path: Path) -> None:
    """`xl/vbaProject.bin` is no compound file at all; it is still a VBA project."""
    types = insert_before(
        "</Types>", f'<Override PartName="/xl/vbaProject.bin" ContentType="{VBA_TYPE}"/>'
    )
    target = with_parts(
        clean,
        tmp_path / "hong.xlsm",
        {"xl/vbaProject.bin": b"synthetic bytes that are not a compound file"},
        {"[Content_Types].xml": types},
    )
    assert detect(target) is True


def test_vba_part_without_content_type_is_vba(clean: Path, tmp_path: Path) -> None:
    target = with_parts(clean, tmp_path / "an.xlsm", {"xl/vbaProject.bin": b"\x00" * 64}, {})
    assert detect(target) is True


def test_vba_relationship_without_its_part_is_vba(clean: Path, tmp_path: Path) -> None:
    relation = insert_before(
        "</Relationships>",
        f'<Relationship Id="rIdVba" Type="{VBA_RELATION}" Target="vbaProject.bin"/>',
    )
    target = with_parts(clean, tmp_path / "mat.xlsm", {}, {"xl/_rels/workbook.xml.rels": relation})
    assert detect(target) is True


def test_unreadable_compound_file_is_vba(tmp_path: Path) -> None:
    """The signature of a compound file, then nothing that olefile can read."""
    target = tmp_path / "hong.xls"
    target.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\xff" * 600)
    assert detect(target) is True


def test_broken_zip_is_vba(tmp_path: Path) -> None:
    target = tmp_path / "hong.xlsx"
    target.write_bytes(b"PK\x03\x04" + b"\x00" * 100)
    assert detect(target) is True


def test_xls_with_a_vba_storage_is_vba(tmp_path: Path) -> None:
    import olefile

    with olefile.OleFileIO(WORKBOOKS / "ROAS.xls") as ole:
        stream = ole.openstream("Workbook").read()
    project: Tree = {
        "VBA": {"dir": b"\x01\x00", "Module1": b"\x00" * 16},
        "PROJECT": b'ID="{0}"\r\n',
    }
    target = tmp_path / "Co macro.xls"
    target.write_bytes(compound_file({"Workbook": stream, "_VBA_PROJECT_CUR": project}))
    assert detect(target) is True


def test_xls_with_only_a_workbook_stream_has_no_vba(tmp_path: Path) -> None:
    """Guard of the test above: the same file without the storage."""
    import olefile

    with olefile.OleFileIO(WORKBOOKS / "ROAS.xls") as ole:
        stream = ole.openstream("Workbook").read()
    target = tmp_path / "Khong macro.xls"
    target.write_bytes(compound_file({"Workbook": stream}))
    assert detect(target) is False


def test_extract_reports_vba_it_cannot_rule_out(clean: Path, tmp_path: Path) -> None:
    """Through the command: a corrupt VBA part gives `vba: {detected: true}` and no modules."""
    root = scanned_project(tmp_path / "project")
    target = with_parts(clean, root / "hong.xlsm", {"xl/vbaProject.bin": b"synthetic"}, {})
    out = tmp_path / "out"
    data = harness(root, "workbook", "extract", str(target), "--out", str(out)).ok()
    assert data["vba_detected"] is True
    vba = load(out / "hong.workbook.yaml")["vba"]
    assert vba["detected"] is True
    assert not vba.get("exports") and not vba.get("modules")


def test_vba_without_exported_text_lists_no_modules(tmp_path: Path) -> None:
    """MKT-002 handed over without its `.vba/` folder: detected, nothing read from the project."""
    root = scanned_project(tmp_path / "project")
    (root / FOLDER).mkdir(parents=True)
    shutil.copy(WORKBOOKS / FILES["MKT-002"], root / FOLDER)
    out = tmp_path / "out"
    harness(
        root, "workbook", "extract", str(root / FOLDER / FILES["MKT-002"]), "--out", str(out)
    ).ok()
    vba = load(out / "chuyen_doi_theo_kenh.workbook.yaml")["vba"]
    assert vba["detected"] is True
    assert not vba.get("exports") and not vba.get("modules")


# --- read_export ----------------------------------------------------------------------------------


def read(report: str) -> dict[str, object]:
    from harness.extractors.excel_workbook.vba import read_export

    text = (WORKBOOKS / f"{FILES[report]}.vba" / "Module1.bas").read_text(encoding="ascii")
    return dict(read_export(text))


def test_read_export_of_ret_003() -> None:
    found = read("RET-003")
    assert set(found) == {"module", "procedures", "operations", "external_connections"}
    assert (found["module"], found["procedures"]) == ("Module1", ["XoaCuaHangDong"])
    operations = [str(op) for op in found["operations"]]  # type: ignore[attr-defined]
    deletes = [op for op in operations if "Delete" in op]
    assert len(deletes) == 1, operations
    assert "XoaCuaHangDong" in deletes[0]
    assert "Rows(i).Delete" in deletes[0]
    assert "CLOSED" in deletes[0], "the If that guards the deletion is part of the operation"
    assert found["external_connections"] == []


def test_read_export_of_mkt_002() -> None:
    found = read("MKT-002")
    assert (found["module"], found["procedures"]) == ("Module1", ["XoaTrung"])
    operations = [str(op) for op in found["operations"]]  # type: ignore[attr-defined]
    removes = [op for op in operations if "RemoveDuplicates" in op]
    assert len(removes) == 1, operations
    assert "XoaTrung" in removes[0]
    assert found["external_connections"] == []


SYNTHETIC = """Attribute VB_Name = "CongCu"
Option Explicit

' Rows(1).Delete is only mentioned in this comment.
Private Sub SapXep()
    ThisWorkbook.Worksheets("Data").Range("A1").CurrentRegion.Sort Key1:=Range("B1"), Header:=xlYes
End Sub

Public Function TaiDuLieu() As Long
    Dim cn As Object
    Set cn = CreateObject("ADODB.Connection")
    cn.Open "Provider=SQLOLEDB;Data Source=legacy-sql99;Initial Catalog=SalesDB;"
    ThisWorkbook.Worksheets("Data").Range("A1").AutoFilter Field:=2, Criteria1:="HN"
    TaiDuLieu = 1
End Function
"""


def test_read_export_finds_functions_sorts_filters_and_connections() -> None:
    from harness.extractors.excel_workbook.vba import read_export

    found = read_export(SYNTHETIC)
    assert found["module"] == "CongCu"
    assert found["procedures"] == ["SapXep", "TaiDuLieu"]
    operations = [str(op) for op in found["operations"]]
    assert any("SapXep" in op and "Sort" in op for op in operations), operations
    assert any("TaiDuLieu" in op and "AutoFilter" in op for op in operations), operations
    assert not any("only mentioned" in op for op in operations), "comments are no operations"
    assert not any("Delete" in op for op in operations), "comments are no operations"
    assert any("legacy-sql99" in str(c) or "ADODB" in str(c) for c in found["external_connections"])
