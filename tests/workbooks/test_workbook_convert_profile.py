"""LibreOffice keeps the settings that turn macros off (D-040, Q-069).

The item syntax of `registrymodifications.xcu` comes from community posts only. If LibreOffice did
not understand it, it would drop the items when it writes the profile back, and macros would run
with the defaults. So the test converts a workbook and reads the profile that LibreOffice left.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from xml.etree import ElementTree

import pytest

pytest.importorskip("olefile")
pytest.importorskip("openpyxl")

from harness.extractors.excel_workbook.convert import NO_MACROS, convert

ROOT = Path(__file__).resolve().parents[2]
ROAS = ROOT / "inventory" / "sources" / "workbooks" / "ROAS.xls"
OOR = "{http://openoffice.org/2001/registry}"

pytestmark = pytest.mark.skipif(
    shutil.which("soffice") is None and shutil.which("libreoffice") is None,
    reason="LibreOffice (`soffice`) is not installed; CI installs it for tests/workbooks",
)


def _kept(profile: Path) -> dict[tuple[str, str], str]:
    root = ElementTree.parse(profile / "user" / "registrymodifications.xcu").getroot()  # noqa: S314  # written by LibreOffice in our temp folder
    found: dict[tuple[str, str], str] = {}
    for item in root.iter("item"):
        for prop in item.iter("prop"):
            value = prop.find("value")
            found[(item.get(f"{OOR}path", ""), prop.get(f"{OOR}name", ""))] = (
                value.text if value is not None and value.text else ""
            )
    return found


def test_the_profile_keeps_macros_off_after_a_conversion(tmp_path: Path) -> None:
    converted = convert(ROAS, tmp_path)
    assert converted.path.is_file()
    kept = _kept(tmp_path / "profile")
    for path, name, value in NO_MACROS:
        assert kept.get((path, name)) == value, (path, name)
