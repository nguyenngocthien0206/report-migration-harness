"""`harness oracle run` as a user runs it (problem `legacy-oracle`, SPEC 6.6, 11.1 step 1).

Solved when:
- Emulated oracle outputs plus postfilters equal golden outputs for every case (through the CLI).

`harness oracle run <ID> [--case NAME] [--mode ...] [--out DIR] --root <root> --json` writes
`<out>/<case>.csv` (`workbook_snapshot.csv` in that mode), by default under `build/oracle/<ID>/`,
and prints the files with their row counts and hashes. It never writes outside `--out` and never
changes the manifest.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import oracle_fixtures
import pytest
from oracle_support import (
    CASES,
    LEGACY_GOLDEN,
    copy_project,
    golden_table,
    harness,
    lines,
    parse_csv_text,
    tree_digest,
)

built = oracle_fixtures.built
demo = oracle_fixtures.demo


@pytest.fixture(scope="module")
def project(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy, so files written by the commands of this module do not leak into others."""
    return copy_project(demo, tmp_path_factory.mktemp("oracle-cli") / "project")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_all_cases_of_a_procedure(project: Path) -> None:
    data = harness(project, "oracle", "run", "RET-002", "--mode", "emulated").ok()
    assert data["id"] == "RET-002"
    assert data["mode"] == "emulated"
    assert data["out"] == "build/oracle/RET-002"
    names = [case["name"] for case in CASES["RET-002"]]
    assert sorted(case["name"] for case in data["cases"]) == sorted(names)
    for case in data["cases"]:
        assert set(case) >= {"name", "file", "rows", "sha256", "as_of", "gating"}
        assert case["file"] == f"build/oracle/RET-002/{case['name']}.csv"
        path = project / case["file"]
        assert path.is_file()
        assert case["sha256"] == _sha(path)
        assert case["as_of"] is None
        assert case["gating"] is True
        _, expected = golden_table("RET-002", case["name"])
        assert case["rows"] == len(expected)
        _, rows = parse_csv_text(path.read_text(encoding="utf-8"), "RET-002")
        assert rows == expected


def test_one_case_of_a_view(project: Path) -> None:
    data = harness(project, "oracle", "run", "TEL-003", "--case", "first_of_june").ok()
    assert data["mode"] == "emulated"
    (case,) = data["cases"]
    assert case["name"] == "first_of_june"
    assert case["rows"] == 11
    text = (project / case["file"]).read_text(encoding="utf-8")
    golden = (LEGACY_GOLDEN / "TEL-003" / "first_of_june.oracle.csv").read_text(encoding="utf-8")
    assert sorted(lines(text)) == sorted(lines(golden))


def test_out_folder_is_chosen(project: Path) -> None:
    out = project / "custom" / "oracle"
    data = harness(
        project, "oracle", "run", "TEL-002", "--case", "feb_2026", "--out", str(out)
    ).ok()
    assert data["out"] == "custom/oracle"
    assert data["cases"][0]["file"] == "custom/oracle/feb_2026.csv"
    assert (out / "feb_2026.csv").is_file()


def test_snapshot_mode_writes_the_snapshot(project: Path) -> None:
    data = harness(project, "oracle", "run", "RET-003", "--case", "q2_2026").ok()
    assert data["mode"] == "snapshot"
    (case,) = data["cases"]
    assert case["rows"] == 9
    _, rows = parse_csv_text((project / case["file"]).read_text(encoding="utf-8"), "RET-003")
    assert rows == golden_table("RET-003", "q2_2026")[1]


def test_emulated_mode_of_a_snapshot_report_runs_every_case(project: Path) -> None:
    data = harness(project, "oracle", "run", "RET-003", "--mode", "emulated").ok()
    assert sorted(case["name"] for case in data["cases"]) == ["q1_2026", "q2_2026"]


def test_workbook_snapshot_mode(project: Path) -> None:
    data = harness(project, "oracle", "run", "RET-001", "--mode", "workbook_snapshot").ok()
    assert data["mode"] == "workbook_snapshot"
    (case,) = data["cases"]
    assert case["file"] == "build/oracle/RET-001/workbook_snapshot.csv"
    assert case["as_of"] == "2026-07-03"
    assert case["gating"] is False
    assert case["rows"] == 18
    assert case["sha256"] == _sha(project / case["file"])


def test_the_file_hash_is_stable(project: Path) -> None:
    first = harness(project, "oracle", "run", "MKT-001", "--case", "feb_2026").ok()
    second = harness(project, "oracle", "run", "MKT-001", "--case", "feb_2026").ok()
    assert first["cases"][0]["sha256"] == second["cases"][0]["sha256"]


def test_nothing_is_written_outside_out_and_the_manifest_stays(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    before = tree_digest(root)
    runs: tuple[tuple[str, list[str]], ...] = (
        ("RET-001", ["--mode", "emulated"]),
        ("RET-002", []),
        ("RET-003", ["--case", "q2_2026"]),
        ("RET-001", ["--mode", "workbook_snapshot"]),
    )
    for number, (report, options) in enumerate(runs):
        out = root / "out" / str(number)
        harness(root, "oracle", "run", report, *options, "--out", str(out)).ok()
    assert tree_digest(root, skip=["out"]) == before
    written = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.csv"))
    assert sorted(set(written) - set(before)) == [
        "out/0/feb_boundary.csv",
        "out/0/h1_2026.csv",
        "out/1/mar_2026.csv",
        "out/1/q2_2026.csv",
        "out/2/q2_2026.csv",
        "out/3/workbook_snapshot.csv",
    ]


def test_json_lists_only_what_was_asked(project: Path) -> None:
    data: Any = harness(project, "oracle", "run", "MKT-002", "--case", "h1_2026").ok()
    assert [case["name"] for case in data["cases"]] == ["h1_2026"]
    assert data["cases"][0]["rows"] == 440
