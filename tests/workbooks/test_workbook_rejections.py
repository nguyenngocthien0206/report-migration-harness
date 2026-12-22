"""Files the extractor refuses, and what it needs to read `.xls` (SPEC 5.4.1, D-040, Q-064).

- `.xlsb` is rejected per D-040 (Q-064): exit 2 with a message naming D-040.
- Password-protected files are rejected with a clear message (exit 2); no password is asked for.
- A file that is no workbook is bad input (exit 2).
- `.xls` needs LibreOffice: without `soffice` on PATH the command exits 3 (missing tool).

The format is told by the content, not by the name: an `.xlsb` package named `.xlsx` is still
refused. All files are synthetic and built here from bytes.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from workbook_support import (
    FILES,
    WORKBOOKS,
    clean_xlsx,
    encrypted_ooxml,
    harness,
    scanned_project,
    xls_with_password,
    xlsb_package,
)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scanned_project(tmp_path_factory.mktemp("wb-rejections") / "project")


def extract(project: Path, file: Path, *, path: str | None = None) -> tuple[int, str]:
    out = project / "build" / f"out-{file.parent.name}-{file.name}"
    env = {"PATH": path} if path is not None else None
    done = harness(project, "workbook", "extract", str(file), "--out", str(out), env=env)
    if done.code != 0:
        assert not out.exists() or not any(out.iterdir()), "a refused file leaves no bundle"
    return done.code, done.message


def test_xlsb_is_rejected_per_d_040(project: Path, tmp_path: Path) -> None:
    code, message = extract(project, xlsb_package(tmp_path / "Bao cao tuan.xlsb"))
    assert code == 2
    assert "D-040" in message
    assert "Bao cao tuan.xlsb" in message


def test_xlsb_named_xlsx_is_still_rejected(project: Path, tmp_path: Path) -> None:
    code, message = extract(project, xlsb_package(tmp_path / "Bao cao tuan.xlsx"))
    assert code == 2
    assert "D-040" in message


def test_encrypted_ooxml_is_rejected(project: Path, tmp_path: Path) -> None:
    code, message = extract(project, encrypted_ooxml(tmp_path / "Bi mat.xlsx"))
    assert code == 2
    assert "password" in message.casefold()


def test_xls_with_filepass_is_rejected_before_conversion(project: Path, tmp_path: Path) -> None:
    """The password is seen in the original file, so LibreOffice is not needed to refuse it."""
    file = xls_with_password(tmp_path / "Bi mat.xls")
    code, message = extract(project, file)
    assert code == 2
    assert "password" in message.casefold()
    code, message = extract(project, file, path="")
    assert code == 2, "refused for its password, not for a missing tool"


def test_xls_without_soffice_is_a_missing_tool(project: Path, tmp_path: Path) -> None:
    file = Path(shutil.copy(WORKBOOKS / "ROAS.xls", tmp_path / "ROAS.xls"))
    code, message = extract(project, file, path="")
    assert code == 3
    assert "libreoffice" in message.casefold()


@pytest.mark.parametrize(
    ("name", "content"),
    [
        pytest.param("ghi chu.xlsx", b"synthetic notes, not a workbook\n", id="text"),
        pytest.param("hong.xlsx", b"PK\x03\x04 broken", id="broken-zip"),
        pytest.param("rong.xlsm", b"", id="empty"),
    ],
)
def test_not_a_workbook_is_bad_input(
    project: Path, tmp_path: Path, name: str, content: bytes
) -> None:
    file = tmp_path / name
    file.write_bytes(content)
    code, message = extract(project, file)
    assert code == 2
    assert message.strip()


def test_missing_file_is_bad_input(project: Path, tmp_path: Path) -> None:
    code, _ = extract(project, tmp_path / "khong co.xlsx")
    assert code == 2


def test_a_plain_workbook_is_read(project: Path, tmp_path: Path) -> None:
    """Guard of this file: the same command works on a clean workbook."""
    code, message = extract(project, clean_xlsx(tmp_path / "Sach.xlsx"))
    assert code == 0, message


def test_recompute_of_a_rejected_file_is_bad_input(project: Path, tmp_path: Path) -> None:
    done = harness(project, "workbook", "recompute", str(xlsb_package(tmp_path / "Tuan.xlsb")))
    assert done.code == 2
    assert "D-040" in done.message


def test_unknown_migration_is_bad_input(project: Path) -> None:
    assert harness(project, "workbook", "recompute", "RET-999").code == 2


@pytest.mark.parametrize("report", ["RET-001"])
def test_rejected_files_do_not_touch_the_workbook_folder(
    project: Path, tmp_path: Path, report: str
) -> None:
    """Nothing is written next to the file that was handed over."""
    folder = tmp_path / "drop"
    folder.mkdir()
    shutil.copy(WORKBOOKS / FILES[report], folder)
    xlsb_package(folder / "Tuan.xlsb")
    before = sorted(path.name for path in folder.iterdir())
    extract(project, folder / "Tuan.xlsb")
    extract(project, folder / FILES[report])
    assert sorted(path.name for path in folder.iterdir()) == before
