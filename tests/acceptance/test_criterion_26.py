"""SPEC 24 criterion 26, legacy extraction (problem `legacy-oracle`).

Solved when: SPEC 24 criterion 26 passes:
- inventory finds all export, ETL and helper objects and links all 8 workbooks to their export
  objects;
- retire candidates are flagged;
- the TEL-002 upstream ETL procedure becomes a shared transform.

The expectations are written by hand from SPEC 15.5 and `demo/README.md` ("Objects without a
report"), never from the output of the scanner. The scan runs on a copy of the repository's
estate; the last tests read the files committed at the repository root.
"""

from __future__ import annotations

import datetime as dt
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
# The workbook tests own the project helpers; they are not on `pythonpath`.
sys.path.insert(0, str(ROOT / "tests" / "workbooks"))

from workbook_support import (  # noqa: E402
    FILES,
    NEVER_USED,
    OBJECTS,
    base_project,
    edit_yaml,
    harness,
    load,
    migration,
    scaffold,
    scan,
)

ETL = "BssDB.dbo.usp_LoadSubscriberDaily"
HELPER = "SalesDB.dbo.fn_QuarterStart"
# demo/README.md: every object of the estate and its role.
ROLES = {
    **dict.fromkeys(OBJECTS.values(), "export"),
    **dict.fromkeys(NEVER_USED, "export"),
    ETL: "etl",
    HELPER: "helper",
}
NOT_SCANNED = "Workbooks are not scanned yet"
TODAY = dt.date(2026, 12, 22)


@pytest.fixture(scope="module")
def planned(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The estate after `inventory scan --workbooks` and `inventory plan`."""
    root = base_project(tmp_path_factory.mktemp("criterion-26") / "project")
    scan(root).ok()
    harness(root, "inventory", "plan").ok()
    return root


@pytest.fixture(scope="module")
def extracted(planned: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy with the 8 migrations created and TEL-002 extracted."""
    root = Path(shutil.copytree(planned, tmp_path_factory.mktemp("criterion-26-x") / "project"))
    scaffold(root)
    harness(root, "extract", "TEL-002").ok()
    return root


def objects(root: Path) -> dict[str, Any]:
    return {
        entry["object"]: entry for entry in load(root / "inventory" / "inventory.yaml")["objects"]
    }


def plan(root: Path) -> Any:
    return load(root / "inventory" / "plan.yaml")


def not_migrated(root: Path) -> dict[str, Any]:
    return {entry["object"]: entry for entry in plan(root)["not_migrated"]}


# --- inventory finds all export, ETL and helper objects ---------------------------------------


def test_inventory_finds_every_export_etl_and_helper_object(planned: Path) -> None:
    found = objects(planned)
    assert set(found) >= set(ROLES), sorted(set(ROLES) - set(found))
    assert {name: found[name]["role"] for name in ROLES} == ROLES


def test_inventory_links_all_8_workbooks_to_their_export_objects(planned: Path) -> None:
    workbooks = {
        Path(entry["file"]).name: entry
        for entry in load(planned / "inventory" / "inventory.yaml")["workbooks"]
    }
    for report, name in FILES.items():
        assert name in workbooks, f"{name} of {report} is not in the inventory"
        linked = [link["object"] for link in workbooks[name]["links"]]
        assert linked == [OBJECTS[report]], (report, linked)


def test_every_export_of_a_report_is_planned_as_a_migration(planned: Path) -> None:
    planned_objects = {entry["object"] for entry in plan(planned)["migrations"]}
    assert planned_objects == set(OBJECTS.values())


# --- retire candidates are flagged ------------------------------------------------------------


def test_never_used_objects_are_retire_candidates(planned: Path) -> None:
    found = objects(planned)
    left_out = not_migrated(planned)
    for name in NEVER_USED:
        assert found[name]["recommendation"] == "retire", name
        assert name in left_out, f"{name} is not in `not_migrated` of plan.yaml"
        assert left_out[name]["recommendation"] == "retire", name
        assert NOT_SCANNED not in left_out[name]["reason"], left_out[name]["reason"]


def test_objects_in_use_are_not_retired(planned: Path) -> None:
    left_out = not_migrated(planned)
    for name in OBJECTS.values():
        assert name not in left_out, name


# --- the TEL-002 upstream ETL procedure becomes a shared transform ---------------------------


def test_etl_procedure_is_absorbed_into_tel_002(planned: Path) -> None:
    left_out = not_migrated(planned)
    assert left_out[ETL]["recommendation"] == "absorb"
    (entry,) = [e for e in plan(planned)["migrations"] if e["object"] == OBJECTS["TEL-002"]]
    assert ETL in entry["upstream"]
    assert objects(planned)[OBJECTS["TEL-002"]]["upstream_chain"] == [ETL]


def test_tel_002_manifest_decides_transform_for_the_etl_procedure(extracted: Path) -> None:
    """Extraction side of "becomes a shared transform": `modeling-patterns` builds it (Q-080)."""
    manifest = load(migration(extracted, "TEL-002") / "migration.yaml")
    assert {"object": ETL, "decision": "transform"} in [
        {key: item[key] for key in ("object", "decision")}
        for item in manifest["legacy"]["upstream"]
    ]


def _lgc_002(root: Path) -> list[Any]:
    from harness.core.standards import check_standards

    report = check_standards(root, today=TODAY)
    assert "LGC-002" in report.rules, "LGC-002 is not an effective rule"
    folder = migration(root, "TEL-002").relative_to(root).as_posix()
    return [
        item
        for item in report.findings
        if item.finding.rule == "LGC-002" and item.finding.location.startswith(folder)
    ]


def test_lgc_002_passes_for_tel_002_after_extract(extracted: Path) -> None:
    assert _lgc_002(extracted) == []


def test_lgc_002_fails_for_tel_002_without_the_decision(extracted: Path, tmp_path: Path) -> None:
    root = Path(shutil.copytree(extracted, tmp_path / "project"))

    def change(data: Any) -> None:
        data["legacy"]["upstream"] = []

    edit_yaml(migration(root, "TEL-002") / "migration.yaml", change)
    found = _lgc_002(root)
    assert found, "LGC-002 must report the ETL procedure without a decision"
    assert any(ETL in item.finding.message for item in found)


# --- what is committed at the repository root ------------------------------------------------


def test_repository_tel_002_lists_the_etl_procedure_as_a_transform() -> None:
    (folder,) = sorted((ROOT / "migrations").glob("TEL-002-*"))
    upstream = load(folder / "migration.yaml")["legacy"]["upstream"]
    assert {"object": ETL, "decision": "transform"} in [
        {key: item[key] for key in ("object", "decision")} for item in upstream
    ]


def test_repository_plan_was_made_after_the_workbook_scan() -> None:
    text = (ROOT / "inventory" / "plan.yaml").read_text(encoding="utf-8")
    assert NOT_SCANNED not in text
    left_out = not_migrated(ROOT)
    for name in NEVER_USED:
        assert left_out[name]["recommendation"] == "retire", name
    assert left_out[ETL]["recommendation"] == "absorb"


def test_repository_inventory_links_all_8_workbooks() -> None:
    workbooks = {
        Path(entry["file"]).name: [link["object"] for link in entry["links"]]
        for entry in load(ROOT / "inventory" / "inventory.yaml")["workbooks"]
    }
    assert {name: workbooks.get(name) for name in FILES.values()} == {
        name: [OBJECTS[report]] for report, name in FILES.items()
    }
