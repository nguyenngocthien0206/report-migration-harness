"""A part that cannot be read is listed for a human review, never dropped in silence (SPEC 6.4).

The extractor still writes the bundle, so the rest of the logic is kept, and `review` names the
part whose pivots, charts or queries are missing.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from workbook_support import FILES, WORKBOOKS, harness, rewrite, scanned_project


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return scanned_project(tmp_path_factory.mktemp("wb-damaged") / "project")


def _extract(project: Path, file: Path) -> dict[str, object]:
    out = project / "build" / f"out-{file.parent.name}"
    return harness(project, "workbook", "extract", str(file), "--out", str(out)).ok()


def _first(source: Path, prefix: str) -> str:
    with zipfile.ZipFile(source) as package:
        return next(n for n in sorted(package.namelist()) if n.startswith(prefix))


def test_a_workbook_that_openpyxl_cannot_open_is_bad_input(project: Path, tmp_path: Path) -> None:
    """openpyxl reads the pivot parts itself; a broken one is exit 2 with the file, no crash."""
    source = WORKBOOKS / FILES["RET-001"]
    pivot = _first(source, "xl/pivotTables/pivotTable")
    copy = rewrite(source, tmp_path / FILES["RET-001"], {pivot: lambda x: x[: len(x) // 2]})
    out = project / "build" / "out-openpyxl"
    done = harness(project, "workbook", "extract", str(copy), "--out", str(out))
    assert done.code == 2, done.text
    assert FILES["RET-001"] in done.message


def test_a_connections_part_that_does_not_parse_is_reviewed(project: Path, tmp_path: Path) -> None:
    source = WORKBOOKS / FILES["TEL-003"]
    part = "xl/connections.xml"
    copy = rewrite(source, tmp_path / FILES["TEL-003"], {part: lambda x: x[: len(x) // 2]})
    data = _extract(project, copy)
    assert any(part in str(reason) for reason in data["review"]), data["review"]  # type: ignore[attr-defined]


def test_a_damaged_data_mashup_is_reviewed(project: Path, tmp_path: Path) -> None:
    source = WORKBOOKS / FILES["TEL-003"]
    part = "customXml/item1.xml"

    def damage(xml: bytes) -> bytes:
        start = xml.index(b">", xml.index(b"<DataMashup")) + 1
        return xml[:start] + b"AAAAAAAAAAAA" + xml[xml.index(b"</DataMashup>") :]

    copy = rewrite(source, tmp_path / FILES["TEL-003"], {part: damage})
    data = _extract(project, copy)
    assert any(part in str(reason) for reason in data["review"]), data["review"]  # type: ignore[attr-defined]
