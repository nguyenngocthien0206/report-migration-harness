"""Generated files that are committed equal what the generator writes today.

Problem `legacy-estate`: nobody edits a workbook, snapshot, usage list or golden answer by hand.
"""

from __future__ import annotations

import csv
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from estate_support import (
    ALL_CASES,
    GOLDEN,
    ROOT,
    SNAPSHOTS,
    SQL_SERVER,
    USAGE,
    WORKBOOKS,
    built,
    differences,
)

from estate.catalog import REPORTS
from estate.expected import oracle, report

FOLDERS = [folder.relative_to(ROOT).as_posix() for folder in (WORKBOOKS, SNAPSHOTS, USAGE, GOLDEN)]


def files(root: Path, folder: str) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted((root / folder).rglob("*"))
        if path.is_file() and path.name != ".gitkeep"
    }


def read_csv(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.reader(file))


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Output of the generator on a machine with another hash seed, clock zone and folder."""
    out = tmp_path_factory.mktemp("generated")
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    result = subprocess.run(
        [sys.executable, str(ROOT / "demo" / "generate.py"), "artifacts", "--out", str(out)],
        cwd=elsewhere,
        env={**os.environ, "PYTHONHASHSEED": "1", "TZ": "America/New_York", "LC_ALL": "C"},
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert not list(elsewhere.iterdir())
    return out


@pytest.mark.parametrize("folder", FOLDERS)
def test_committed_files_are_what_the_generator_writes(generated: Path, folder: str) -> None:
    fresh, committed = files(generated, folder), files(ROOT, folder)
    assert fresh
    assert sorted(fresh) == sorted(committed)
    changed = [name for name, data in fresh.items() if committed[name] != data]
    assert changed == [], "run `uv run python demo/generate.py artifacts`"


def test_the_generator_writes_only_into_these_folders(generated: Path) -> None:
    found = {name for folder in FOLDERS for name in files(generated, folder)}
    assert set(files(generated, ".")) == found


# --- golden answers and the snapshot ------------------------------------------------------------


def test_golden_files_are_exactly_the_cases() -> None:
    expected = {f"{r}/{case}.{kind}.csv" for r, case in ALL_CASES for kind in ("oracle", "report")}
    found = {p.relative_to(GOLDEN).as_posix() for p in GOLDEN.rglob("*") if p.is_file()}
    assert found == expected


@pytest.mark.parametrize("kind", ["oracle", "report"])
@pytest.mark.parametrize(("report_id", "case"), ALL_CASES)
def test_golden_file_is_the_answer(report_id: str, case: str, kind: str) -> None:
    table = (oracle if kind == "oracle" else report)(built(), report_id, case)
    header, *rows = read_csv(GOLDEN / report_id / f"{case}.{kind}.csv")
    assert header == list(table.columns)
    assert differences(rows, table.rows) == []


def test_snapshot_is_the_procedure_result_that_users_kept() -> None:
    (path,) = SNAPSHOTS.glob("*.csv")
    table = oracle(built(), "RET-003", REPORTS["RET-003"].cases[0].name)
    header, *rows = read_csv(path)
    assert header == list(table.columns)
    assert differences(rows, table.rows) == []
    # The snapshot still has the closed stores: the workbook deletes them.
    assert "CLOSED" in {row[header.index("StoreStatus")] for row in rows}
    digest = path.with_name(f"{path.name}.sha256").read_text(encoding="utf-8").split()
    assert digest == [hashlib.sha256(path.read_bytes()).hexdigest(), path.name]


# --- usage --------------------------------------------------------------------------------------


def usage_rows(name: str) -> list[dict[str, str]]:
    with (USAGE / name).open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def scripted_objects() -> dict[tuple[str, str, str], str]:
    """Views, procedures and functions with their type."""
    return {
        (path.parts[-3], *path.stem.split(".")): path.parts[-2].removesuffix("s")  # type: ignore[misc]
        for path in SQL_SERVER.rglob("*.sql")
        if path.parts[-2] != "tables"
    }


def test_usage_names_every_object_that_exists_and_no_other() -> None:
    rows = usage_rows("object_usage.csv")
    found = {(row["database"], row["schema"], row["object"]): row["type"] for row in rows}
    assert len(found) == len(rows)
    assert found == scripted_objects()


def test_some_export_objects_are_retire_candidates() -> None:
    rows = usage_rows("object_usage.csv")
    unused = {row["object"] for row in rows if int(row["executions_180d"]) == 0}
    reports = {r.object for r in REPORTS.values()}
    assert len([name for name in unused if "_Export" in name]) >= 2
    assert not unused & reports, "a report of the demo must be in use"
    for row in rows:  # no execution in 180 days before the freeze of 2026-07-03
        last = row["last_executed_on"]
        assert (last >= "2026-01-04") == (int(row["executions_180d"]) > 0), row


def test_jobs_run_objects_that_exist() -> None:
    rows = usage_rows("agent_jobs.csv")
    known = scripted_objects()
    started = set()
    for row in rows:
        names = re.findall(r"\b(\w+)\.(\w+)", row["command"])
        assert names, row
        for schema, name in names:
            assert (row["database"], schema, name) in known, row
            started.add(name)
    assert "usp_LoadSubscriberDaily" in started, "TEL-002 depends on this nightly job"
