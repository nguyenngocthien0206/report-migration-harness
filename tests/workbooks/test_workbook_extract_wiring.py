"""`harness extract <ID>` writes the bundles of the workbooks linked to its object (SPEC 5.4.1).

After `inventory scan --workbooks`, extract writes `legacy/workbooks/<slug>.workbook.yaml` for
every workbook linked to `legacy.object`, lists them in `legacy.workbooks` of the manifest, and
fills `workbooks[]` and `complexity.workbook_logic_items` of `legacy/bundle.yaml` from the links
of the inventory. Without a workbook scan nothing about workbooks is written (as before).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
import workbook_fixtures
from workbook_support import (
    FILES,
    HAS_SOFFICE,
    NO_SOFFICE,
    SLUGS,
    base_project,
    entries,
    harness,
    load,
    migration,
    report_ids,
    scaffold,
)

scanned_run = workbook_fixtures.scanned_run
scanned = workbook_fixtures.scanned
extracted = workbook_fixtures.extracted


def legacy(extracted: dict[str, Any], report: str) -> Path:
    done = extracted[report]
    assert done.code == 0, f"extract {report} gives {done.code}: {done.text}"
    return migration(extracted["root"], report) / "legacy"


def bundle_file(report: str) -> str:
    return f"legacy/workbooks/{SLUGS[report]}.workbook.yaml"


@pytest.mark.parametrize("report", report_ids())
def test_manifest_lists_the_workbook_bundle(extracted: dict[str, Any], report: str) -> None:
    folder = legacy(extracted, report)
    manifest = load(folder.parent / "migration.yaml")
    assert manifest["legacy"]["workbooks"] == [bundle_file(report)]
    assert (folder.parent / bundle_file(report)).is_file()
    assert sorted(p.name for p in (folder / "workbooks").iterdir()) == [
        f"{SLUGS[report]}.workbook.yaml"
    ]


@pytest.mark.parametrize("report", report_ids())
def test_object_bundle_summarizes_its_workbook(extracted: dict[str, Any], report: str) -> None:
    from harness.core.artifacts.legacy import Bundle

    folder = legacy(extracted, report)
    data = load(folder / "bundle.yaml")
    Bundle.model_validate(data)
    entry = entries(extracted["root"])[FILES[report]]
    (link,) = [item for item in entry["links"] if item["object"] in _object_of(data)]
    assert data["workbooks"] == [
        {"bundle": bundle_file(report), "link": link["method"], "confidence": link["confidence"]}
    ]
    assert data["complexity"]["workbook_logic_items"] == entry["logic_items"]


def _object_of(data: Any) -> set[str]:
    obj = data["object"]
    return {f"{obj['database']}.{obj['schema']}.{obj['name']}"}


@pytest.mark.parametrize("report", [r for r in FILES if r != "TEL-002"])
def test_workbook_logic_raises_the_complexity(extracted: dict[str, Any], report: str) -> None:
    if report == "MKT-001" and not HAS_SOFFICE:
        pytest.skip(NO_SOFFICE)
    data = load(legacy(extracted, report) / "bundle.yaml")
    assert data["complexity"]["workbook_logic_items"] > 0


def test_extract_output_names_the_workbook_bundle(extracted: dict[str, Any]) -> None:
    output = extracted["RET-001"].ok()
    assert any(file.endswith(bundle_file("RET-001")) for file in output["files"]), output["files"]


def test_extracted_project_passes_lint(extracted: dict[str, Any]) -> None:
    done = harness(extracted["root"], "lint")
    assert (done.data or {}).get("status") == "pass", done.text


def test_extract_twice_changes_nothing(extracted: dict[str, Any], tmp_path: Path) -> None:
    root = Path(shutil.copytree(extracted["root"], tmp_path / "project"))
    folder = migration(root, "TEL-003") / "legacy" / "workbooks"
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    harness(root, "extract", "TEL-003").ok()
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_without_a_workbook_scan_no_workbook_bundle_is_written(tmp_path: Path) -> None:
    root = base_project(tmp_path / "project")
    harness(root, "inventory", "scan", "--source", "sqlserver").ok()
    scaffold(root)
    harness(root, "extract", "RET-001").ok()
    folder = migration(root, "RET-001")
    assert not (folder / "legacy" / "workbooks").exists()
    assert not load(folder / "migration.yaml")["legacy"].get("workbooks")
    data = load(folder / "legacy" / "bundle.yaml")
    assert (data["workbooks"], data["complexity"]["workbook_logic_items"]) == ([], 0)


def test_extract_without_workbooks_needs_no_excel_extra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a scanned workbook that reads the object needs the `excel` extra (SPEC 22)."""
    from harness import cli_inventory
    from harness.errors import BindingNotInstalledError

    def missing(root: Path) -> Any:
        raise BindingNotInstalledError("extractors", "excel_workbook", "excel")

    root = base_project(tmp_path / "project")
    harness(root, "inventory", "scan", "--source", "sqlserver").ok()
    scaffold(root)
    monkeypatch.setattr(cli_inventory, "workbook_reader", missing)
    harness(root, "extract", "RET-001").ok()


def test_extract_without_an_inventory_file(tmp_path: Path) -> None:
    root = base_project(tmp_path / "project", workbooks=False)
    harness(root, "inventory", "scan", "--source", "sqlserver").ok()
    scaffold(root)
    (root / "inventory" / "inventory.yaml").unlink()
    harness(root, "extract", "RET-001").ok()


def test_workbook_extract_of_a_file_without_an_inventory(tmp_path: Path) -> None:
    root = base_project(tmp_path / "project")
    done = harness(root, "workbook", "extract", f"inventory/sources/workbooks/{FILES['RET-001']}")
    data = done.ok()
    assert data["bundle"].endswith(f"{SLUGS['RET-001']}.workbook.yaml")
    written = load(root / data["bundle"])  # an absolute path stays absolute
    assert all(source.get("linked_object") is None for source in written["data_sources"])
