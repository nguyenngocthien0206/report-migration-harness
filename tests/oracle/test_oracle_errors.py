"""`harness oracle run` refuses what it cannot answer exactly (problem `legacy-oracle`).

Exit codes (SPEC 6.6, `harness.errors`):
- 1: the snapshot file does not have the hash of `legacy.oracle.sha256`;
- 2: unknown case or migration, a mode without its block, `emulated` on a dialect without
  corrections, a filter or `legacy_expr` with a function outside the canonical catalog or a column
  that the oracle does not return, a procedure with procedural features but no emulation, a
  parameter that the procedure does not have or a missing one, a snapshot asked for another case
  than the first one, a later result set in mode `live` or `emulated`;
- 3: `live` mode when the legacy server cannot be reached.

The messages are checked loosely: they name what is wrong.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import oracle_fixtures
import pytest
from oracle_support import (
    copy_project,
    edit_yaml,
    harness,
    migration,
    set_case,
    set_dialect,
    set_oracle,
    sha256_file,
    tree_digest,
)

built = oracle_fixtures.built
demo = oracle_fixtures.demo


@pytest.fixture
def root(demo: Path, tmp_path: Path) -> Path:
    return copy_project(demo, tmp_path / "project")


def oracle(root: Path, report: str, *options: str, env: Mapping[str, str] | None = None) -> Any:
    return harness(root, "oracle", "run", report, *options, env=env)


def refused(done: Any, code: int, *texts: str) -> None:
    assert done.code == code, f"expected exit {code}, got {done.code}: {done.text}"
    message = done.message.lower()
    for text in texts:
        assert text.lower() in message, f"{text!r} is not in: {done.message}"


# --- 2: what the manifest or the command asks cannot be answered --------------------------------


def test_unknown_case(root: Path) -> None:
    refused(oracle(root, "RET-002", "--case", "apr_2031"), 2, "apr_2031")


def test_unknown_migration(root: Path) -> None:
    refused(oracle(root, "RET-999"), 2, "RET-999")


def test_snapshot_mode_without_a_snapshot(root: Path) -> None:
    refused(oracle(root, "RET-001", "--case", "h1_2026", "--mode", "snapshot"), 2, "snapshot")


def test_workbook_snapshot_mode_without_its_block(root: Path) -> None:
    refused(oracle(root, "RET-002", "--mode", "workbook_snapshot"), 2, "workbook_snapshot")


def test_unknown_mode(root: Path) -> None:
    done = oracle(root, "RET-002", "--mode", "replayed")
    assert done.code == 2, done.text


def test_snapshot_answers_only_the_first_case(root: Path) -> None:
    """The snapshot is the result of 2026Q2 (`q2_2026`), the first case."""
    refused(oracle(root, "RET-003", "--case", "q1_2026", "--mode", "snapshot"), 2, "q2_2026")


@pytest.mark.parametrize("dialect", ["postgres", "mysql"])
def test_emulated_on_a_dialect_without_corrections(root: Path, dialect: str) -> None:
    set_dialect(root, "salesdb", dialect)
    done = oracle(root, "RET-001", "--case", "feb_boundary", "--mode", "emulated")
    refused(done, 2, dialect)


def test_another_dialect_does_not_change_other_systems(root: Path) -> None:
    set_dialect(root, "salesdb", "postgres")
    oracle(root, "TEL-001", "--case", "feb_boundary", "--mode", "emulated").ok()


@pytest.mark.parametrize(
    ("postfilter", "named"),
    [
        ("isnull(CategoryCode, '') <> 'GIFT'", "isnull"),
        ("len(CategoryCode) > 0", "len"),
        ("CategoryCode <> 'GIFT' and getdate() > '2026-01-01'", "getdate"),
    ],
)
def test_postfilter_with_a_function_outside_the_catalog(
    root: Path, postfilter: str, named: str
) -> None:
    set_oracle(root, "RET-002", postfilter=postfilter)
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, named)


def test_postfilter_with_a_column_the_oracle_does_not_return(root: Path) -> None:
    set_oracle(root, "RET-002", postfilter="Category <> 'GIFT'")
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, "Category")


def test_postfilter_with_a_table_column_is_not_a_result_column(root: Path) -> None:
    """`IsDeleted` is a column of `SalesOrder`, not of the view."""
    set_oracle(root, "RET-001", postfilter="IsDeleted = 0")
    refused(oracle(root, "RET-001", "--case", "h1_2026"), 2, "IsDeleted")


def test_postfilter_with_tool_templating(root: Path) -> None:
    set_oracle(root, "RET-002", postfilter="CategoryCode <> '{{ var(\"gift\") }}'")
    assert oracle(root, "RET-002", "--case", "q2_2026").code == 2


def test_postfilter_with_a_parameter_the_case_does_not_have(root: Path) -> None:
    set_oracle(root, "RET-002", postfilter="RankNo <= :Limit")
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, "Limit")


def test_legacy_filter_with_a_column_the_oracle_does_not_return(root: Path) -> None:
    set_case(root, "TEL-001", "h1_2026", legacy_filter="UsageDate >= '2026-01-01'")
    refused(oracle(root, "TEL-001", "--case", "h1_2026"), 2, "UsageDate")


def test_legacy_filter_with_a_function_outside_the_catalog(root: Path) -> None:
    set_case(root, "TEL-001", "h1_2026", legacy_filter="left(ReportMonth, 4) = '2026'")
    refused(oracle(root, "TEL-001", "--case", "h1_2026"), 2, "left")


def test_legacy_expr_with_a_function_outside_the_catalog(root: Path) -> None:
    def change(data: Any) -> None:
        data["parity"]["measures"]["NetRevenueRaw"]["legacy_expr"] = "ceiling(NetRevenueRaw)"

    edit_yaml(migration(root, "RET-001") / "migration.yaml", change)
    refused(oracle(root, "RET-001", "--case", "h1_2026"), 2, "ceiling")


def test_legacy_expr_with_a_column_the_oracle_does_not_return(root: Path) -> None:
    def change(data: Any) -> None:
        data["parity"]["measures"]["NetRevenueRaw"]["legacy_expr"] = "round(NetRevenue, 0)"

    edit_yaml(migration(root, "RET-001") / "migration.yaml", change)
    refused(oracle(root, "RET-001", "--case", "h1_2026"), 2, "NetRevenue")


@pytest.mark.parametrize(
    "out",
    ["migrations/RET-002-x/legacy", "migrations/RET-002-x/evidence/g1", "evals/reference/RET-002"],
)
def test_answers_are_not_written_into_protected_folders(root: Path, out: str) -> None:
    before = tree_digest(root)
    refused(oracle(root, "RET-002", "--case", "mar_2026", "--out", out), 2, "protected")
    assert tree_digest(root) == before


@pytest.mark.parametrize("mode", ["emulated", "live"])
def test_a_later_result_set_is_refused_in_live_and_emulated_mode(root: Path, mode: str) -> None:
    """Both modes read the first result set of the object only (Q-079)."""

    def second_result_set(data: Any) -> None:
        later = copy.deepcopy(data["result_sets"][0])
        later["index"] = 1
        data["result_sets"].append(later)

    def second_dataset(data: Any) -> None:
        data["legacy"]["dataset"] = 1

    folder = migration(root, "RET-001")
    edit_yaml(folder / "legacy" / "bundle.yaml", second_result_set)
    edit_yaml(folder / "migration.yaml", second_dataset)
    refused(oracle(root, "RET-001", "--case", "h1_2026", "--mode", mode), 2, "result set 1")


@pytest.mark.parametrize("report", ["RET-002", "TEL-002"])
def test_procedural_features_need_an_emulation_in_emulated_mode(root: Path, report: str) -> None:
    set_oracle(root, report, emulation=None)
    case = {"RET-002": "q2_2026", "TEL-002": "jun_2026"}[report]
    refused(oracle(root, report, "--case", case, "--mode", "emulated"), 2, "emulation")


def test_an_emulation_that_is_missing(root: Path) -> None:
    (migration(root, "RET-002") / "legacy" / "emulation.sql").unlink()
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, "emulation.sql")


def test_a_parameter_the_procedure_does_not_have(root: Path) -> None:
    params = {"FromDate": "2026-04-01", "ToDate": "2026-06-30", "TopN": 20, "Region": "HCM"}
    set_case(root, "RET-002", "q2_2026", legacy_params=params)
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, "Region")


def test_a_missing_parameter(root: Path) -> None:
    set_case(root, "RET-002", "q2_2026", legacy_params={"FromDate": "2026-04-01", "TopN": 20})
    refused(oracle(root, "RET-002", "--case", "q2_2026"), 2, "ToDate")


def test_a_parameter_of_a_procedure_without_procedural_features(root: Path) -> None:
    set_case(root, "MKT-001", "jun_2026", legacy_params={})
    refused(oracle(root, "MKT-001", "--case", "jun_2026"), 2, "Month")


def test_refusals_write_nothing(root: Path) -> None:
    before = tree_digest(root)
    assert oracle(root, "RET-002", "--case", "apr_2031").code == 2
    assert tree_digest(root) == before


# --- 1: a snapshot that changed -----------------------------------------------------------------


def test_snapshot_whose_hash_differs(root: Path) -> None:
    folder = migration(root, "RET-003")
    path = next((folder / "legacy" / "snapshot").glob("*.csv"))
    expected = sha256_file(path)
    path.write_text(path.read_text(encoding="utf-8").replace("2.2355", "2.2356"), "utf-8")
    found = sha256_file(path)
    refused(oracle(root, "RET-003", "--case", "q2_2026"), 1, expected, found)


def test_a_snapshot_whose_hash_differs_writes_no_oracle(root: Path) -> None:
    folder = migration(root, "RET-003")
    path = next((folder / "legacy" / "snapshot").glob("*.csv"))
    path.write_text(path.read_text(encoding="utf-8") + "CH99,X,OPEN,0.00,0.00,\n", "utf-8")
    assert oracle(root, "RET-003", "--case", "q2_2026").code == 1
    assert not (root / "build" / "oracle" / "RET-003" / "q2_2026.csv").exists()


# --- 3: the legacy server cannot be reached -----------------------------------------------------


def test_live_mode_without_a_server(root: Path) -> None:
    env = {"SALESDB_URL": "sqlite:////nonexistent-dir/x.db"}
    done = oracle(root, "RET-001", "--case", "h1_2026", "--mode", "live", env=env)
    assert done.code == 3, done.text
    # The URL is the value of a secret (SEC-003): it never shows.
    assert env["SALESDB_URL"] not in done.text
