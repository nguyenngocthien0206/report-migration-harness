"""Emulated oracle outputs, plus postfilters, equal the golden outputs (problem `legacy-oracle`).

Solved when:
- Emulated oracle outputs plus postfilters equal golden outputs for every case.

Owner decisions: the emulated oracle of every one of the 16 cases (with its `legacy_params` or
`legacy_filter`) equals `<case>.oracle.csv`; where Excel only filters rows, the postfilter gives
`<case>.report.csv` (RET-002 gift category, RET-003 closed stores) or the oracle rows without the
test SIM prefixes (TEL-001); RET-001's `legacy_expr` reproduces the Excel ROUND column; RET-001's
workbook snapshot is the pasted data of 2026-07-03 and does not gate.

Values are compared after typing both sides by the bundle types (`decimal(p,s)` as Decimal with
scale s), because the golden file of MKT-002 writes `RevenueVND` without its two decimals.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import oracle_fixtures
import pytest
from oracle_support import (
    ALL_CASES,
    AS_OF,
    CASES,
    EMULATED_WITH_FILE,
    EMULATION_GOLDEN,
    LEGACY_GOLDEN,
    TEST_SIM_PREFIXES,
    add_case,
    as_csv,
    change_parity,
    check_types,
    copy_project,
    golden_name,
    golden_table,
    lines,
    none_first,
    parse_csv_text,
    read_csv,
    result_types,
    run,
    set_case,
    set_oracle,
)

built = oracle_fixtures.built
demo = oracle_fixtures.demo

# MKT-002 is the one golden file whose text does not carry the scale of its decimal column.
TEXT_EXACT = [pytest.param(r, c, id=f"{r}-{c}") for r, c in ALL_CASES if r != "MKT-002"]
CASE_IDS = [pytest.param(r, c, id=f"{r}-{c}") for r, c in ALL_CASES]


def test_golden_emulations_exist() -> None:
    """The owner-reviewed emulation of every procedure with temp tables (SPEC 15.5)."""
    for report in EMULATED_WITH_FILE:
        path = EMULATION_GOLDEN / report / "emulation.sql"
        assert path.is_file(), f"{path.relative_to(EMULATION_GOLDEN.parents[2])} is missing"
        assert path.read_text(encoding="utf-8").strip()


def test_the_project_was_built(built: dict[str, Any]) -> None:
    for report in CASES:
        done = built[report]
        assert done.code == 0, f"harness extract {report} gives {done.code}: {done.text}"


# --- the oracle of every case ------------------------------------------------------------------


@pytest.mark.parametrize(("report", "case"), CASE_IDS)
def test_emulated_oracle_equals_the_golden_oracle(demo: Path, report: str, case: str) -> None:
    result = run(demo, report, case, mode="emulated")
    columns, expected = golden_table(report, case)
    assert result.columns == columns
    assert list(result.rows) == expected
    assert result.mode == "emulated"
    assert result.case == case
    assert result.as_of is None
    assert result.gating is True


@pytest.mark.parametrize(("report", "case"), CASE_IDS)
def test_oracle_rows_are_typed_by_the_bundle_and_sorted(demo: Path, report: str, case: str) -> None:
    result = run(demo, report, case, mode="emulated")
    assert isinstance(result.rows, tuple)
    assert all(isinstance(row, tuple) for row in result.rows)
    assert check_types(report, result.columns, result.rows) == []
    assert list(result.rows) == sorted(result.rows, key=none_first)


@pytest.mark.parametrize(("report", "case"), TEXT_EXACT)
def test_csv_text_has_the_lines_of_the_golden_file(demo: Path, report: str, case: str) -> None:
    text = as_csv(run(demo, report, case, mode="emulated"))
    assert "\r" not in text
    assert text.endswith("\n")
    path = LEGACY_GOLDEN / report / f"{golden_name(report, case)}.oracle.csv"
    golden = lines(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    found = lines(text)
    assert found[0] == golden[0]
    assert sorted(found[1:]) == sorted(golden[1:])


def test_csv_text_writes_decimals_with_their_scale(demo: Path) -> None:
    """MKT-002 `RevenueVND` is decimal(18,2): `1253000.00`, whatever the golden file says."""
    text = as_csv(run(demo, "MKT-002", "feb_boundary", mode="emulated"))
    header, rows = parse_csv_text(text, "MKT-002")
    _, expected = golden_table("MKT-002", "feb_boundary")
    assert rows == expected
    position = header.index("RevenueVND")
    for line in lines(text)[1:]:
        value = line.split(",")[position]
        assert value.count(".") == 1
        assert len(value.split(".")[1]) == 2, line


def test_csv_text_writes_null_as_empty_and_times_with_seconds(demo: Path) -> None:
    text = as_csv(run(demo, "RET-003", "q2_2026", mode="emulated"))
    closed = [line for line in lines(text) if line.startswith("CH03,")]
    assert closed == ["CH03,Cửa hàng mẫu Hà Nội 3,CLOSED,0.00,0.00,"]
    hours = as_csv(run(demo, "TEL-003", "first_of_june", mode="emulated"))
    assert "2026-05-31 17:00:00,USSD,1,20000.00" in lines(hours)


def test_default_mode_is_the_one_of_the_manifest(demo: Path) -> None:
    assert run(demo, "TEL-001", "feb_boundary").mode == "emulated"
    assert run(demo, "RET-003", "q2_2026").mode == "snapshot"


# --- snapshot ---------------------------------------------------------------------------------


def test_snapshot_equals_the_golden_oracle(demo: Path) -> None:
    result = run(demo, "RET-003", "q2_2026")
    columns, expected = golden_table("RET-003", "q2_2026")
    assert result.mode == "snapshot"
    assert result.columns == columns
    assert list(result.rows) == expected
    assert check_types("RET-003", result.columns, result.rows) == []
    assert result.gating is True


# --- postfilters: what Excel filters ------------------------------------------------------------


@pytest.fixture(scope="module")
def filtered(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo project with the owner-approved postfilters of RET-002, RET-003 and TEL-001."""
    root = copy_project(demo, tmp_path_factory.mktemp("oracle-postfilter") / "project")
    set_oracle(root, "RET-002", postfilter="CategoryCode <> 'GIFT'")
    set_oracle(root, "RET-003", postfilter="StoreStatus <> 'CLOSED'")
    prefixes = ", ".join(f"'{prefix}'" for prefix in TEST_SIM_PREFIXES)
    set_oracle(root, "TEL-001", postfilter=f"MsisdnPrefix not in ({prefixes})")
    return root


def _report_rows(report: str, case: str) -> list[tuple[Any, ...]]:
    return golden_table(report, case, "report")[1]


@pytest.mark.parametrize("case", ["q2_2026", "mar_2026"])
def test_postfilter_gift_category_gives_the_report(filtered: Path, case: str) -> None:
    result = run(filtered, "RET-002", case, mode="emulated")
    columns, expected = golden_table("RET-002", case, "report")
    assert result.columns == columns
    assert list(result.rows) == expected
    assert len(expected) < len(golden_table("RET-002", case)[1]), "GIFT rows must exist"


@pytest.mark.parametrize("case", ["q2_2026", "q1_2026"])
def test_postfilter_closed_stores_gives_the_report_emulated(filtered: Path, case: str) -> None:
    result = run(filtered, "RET-003", case, mode="emulated")
    columns, expected = golden_table("RET-003", case, "report")
    assert result.columns == columns
    assert list(result.rows) == expected


def test_postfilter_closed_stores_gives_the_report_on_the_snapshot(filtered: Path) -> None:
    result = run(filtered, "RET-003", "q2_2026", mode="snapshot")
    assert result.mode == "snapshot"
    assert list(result.rows) == _report_rows("RET-003", "q2_2026")


@pytest.mark.parametrize("case", ["h1_2026", "feb_boundary"])
def test_postfilter_test_sim_prefixes_are_hidden(filtered: Path, case: str) -> None:
    columns, oracle_rows = golden_table("TEL-001", case)
    position = columns.index("MsisdnPrefix")
    expected = [row for row in oracle_rows if row[position] not in TEST_SIM_PREFIXES]
    assert len(expected) < len(oracle_rows), "the golden oracle must have test SIM rows"
    result = run(filtered, "TEL-001", case, mode="emulated")
    assert result.columns == columns
    assert list(result.rows) == expected


def test_postfilter_binds_parameters_of_the_case(filtered: Path) -> None:
    """`:TopN` comes from `legacy_params` of each case."""
    set_oracle(filtered, "RET-002", postfilter="RankNo < :TopN")
    try:
        for case, top in (("q2_2026", 20), ("mar_2026", 10)):
            result = run(filtered, "RET-002", case, mode="emulated")
            columns, expected = golden_table("RET-002", case)
            rank = columns.index("RankNo")
            assert list(result.rows) == [row for row in expected if row[rank] < top]
            assert len(result.rows) == top - 1
    finally:
        set_oracle(filtered, "RET-002", postfilter="CategoryCode <> 'GIFT'")


# --- legacy_expr: what Excel computes -----------------------------------------------------------


@pytest.fixture(scope="module")
def rounded(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """RET-001 with the Excel ROUND column as `legacy_expr` of its measure."""
    root = copy_project(demo, tmp_path_factory.mktemp("oracle-legacy-expr") / "project")

    def change(parity: Any) -> None:
        parity["measures"]["NetRevenueRaw"]["legacy_expr"] = "round(NetRevenueRaw, 0)"

    change_parity(root, "RET-001", change)
    return root


@pytest.mark.parametrize("case", ["h1_2026", "feb_boundary"])
def test_legacy_expr_reproduces_the_excel_round_column(rounded: Path, case: str) -> None:
    result = run(rounded, "RET-001", case, mode="emulated")
    assert result.columns == ("ReportMonth", "Region", "NetRevenueRaw", "OrderCount")
    header, rows = read_csv(LEGACY_GOLDEN / "RET-001" / f"{case}.report.csv")
    assert header == ["ReportMonth", "Region", "NetRevenue", "OrderCount"]
    expected = {(m, r): (Decimal(net), int(count)) for m, r, net, count in rows}
    found = {(m, r): (net, count) for m, r, net, count in result.rows}
    assert set(found) == set(expected)
    for key, (net, count) in found.items():
        assert isinstance(net, Decimal), key
        assert net == expected[key][0], key
        assert net == net.to_integral_value(), key
        assert count == expected[key][1], key


def test_legacy_expr_does_not_change_the_other_columns(rounded: Path) -> None:
    result = run(rounded, "RET-001", "feb_boundary", mode="emulated")
    _, raw = golden_table("RET-001", "feb_boundary")
    assert [row[:2] + row[3:] for row in result.rows] == [row[:2] + row[3:] for row in raw]
    assert [row[2] for row in result.rows] != [row[2] for row in raw]


# --- workbook snapshot ------------------------------------------------------------------------


def test_workbook_snapshot_is_the_pasted_data(demo: Path) -> None:
    result = run(demo, "RET-001", None, mode="workbook_snapshot")
    assert result.mode == "workbook_snapshot"
    assert result.as_of == AS_OF
    assert isinstance(result.as_of, dt.date)
    assert result.gating is False
    assert result.case is None
    columns, expected = golden_table("RET-001", "h1_2026")
    assert set(columns) <= set(result.columns)
    assert check_types("RET-001", result.columns, result.rows) == []
    positions = [result.columns.index(name) for name in columns]
    found = sorted((tuple(row[i] for i in positions) for row in result.rows), key=none_first)
    assert len(found) == len(expected)
    for got, want in zip(found, expected, strict=True):
        assert got[:2] == want[:2]
        # Numbers: Excel keeps doubles, so compare as numbers at the scale of the bundle.
        assert Decimal(str(got[2])).quantize(Decimal("0.000001")) == want[2], (got, want)
        assert Decimal(str(got[3])) == want[3], (got, want)


def test_workbook_snapshot_gates_only_when_the_owner_says_so(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    snapshot = {"sheet": "Data", "range": "A1:D19", "as_of": "2026-07-03", "gating": True}
    set_oracle(root, "RET-001", workbook_snapshot=snapshot)
    assert run(root, "RET-001", None, mode="workbook_snapshot").gating is True


def test_workbook_snapshot_applies_the_legacy_filter_of_a_case(demo: Path) -> None:
    """Q-075: `legacy_filter` applies in every mode once a case is named (problem `parity`)."""
    result = run(demo, "RET-001", "feb_boundary", mode="workbook_snapshot")
    assert result.mode == "workbook_snapshot"
    assert result.case == "feb_boundary"
    month, region = result.columns.index("ReportMonth"), result.columns.index("Region")
    assert sorted((row[month], row[region]) for row in result.rows) == [
        ("2026-02", "DN"),
        ("2026-02", "HCM"),
        ("2026-02", "HN"),
    ]


def test_workbook_snapshot_without_a_case_returns_every_pasted_row(demo: Path) -> None:
    result = run(demo, "RET-001", None, mode="workbook_snapshot")
    assert len(result.rows) == 18
    assert len({row[result.columns.index("ReportMonth")] for row in result.rows}) == 6


# --- odd inputs -------------------------------------------------------------------------------


def test_a_quote_in_a_parameter_is_bound_as_text(demo: Path, tmp_path: Path) -> None:
    """`@Quarter char(6)` takes the first 6 characters; the quote must not break the SQL."""
    root = copy_project(demo, tmp_path / "project")
    add_case(root, "RET-003", {"name": "quoted", "legacy_params": {"Quarter": "2026Q2'x"}})
    result = run(root, "RET-003", "quoted", mode="emulated")
    assert list(result.rows) == golden_table("RET-003", "q2_2026")[1]


def test_null_in_a_filtered_column_is_not_kept(demo: Path, tmp_path: Path) -> None:
    """SQL three-valued logic: `Turnover > 1` drops the store without inventory (null)."""
    root = copy_project(demo, tmp_path / "project")
    set_oracle(root, "RET-003", postfilter="Turnover > 1")
    columns, rows = golden_table("RET-003", "q2_2026")
    turnover = columns.index("Turnover")
    assert any(row[turnover] is None for row in rows), "the golden oracle has a null turnover"
    result = run(root, "RET-003", "q2_2026", mode="emulated")
    assert list(result.rows) == [r for r in rows if r[turnover] is not None and r[turnover] > 1]


def test_is_null_keeps_the_null_row(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    set_oracle(root, "RET-003", postfilter="Turnover is null")
    result = run(root, "RET-003", "q2_2026", mode="emulated")
    assert [row[0] for row in result.rows] == ["CH03"]
    assert result.rows[0][-1] is None


def test_an_empty_result_keeps_its_columns(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    set_case(root, "RET-001", "feb_boundary", legacy_filter="ReportMonth = '2030-01'")
    result = run(root, "RET-001", "feb_boundary", mode="emulated")
    assert result.rows == ()
    assert result.columns == tuple(result_types("RET-001"))
    assert as_csv(result) == "ReportMonth,Region,NetRevenueRaw,OrderCount\n"


def test_legacy_filter_and_postfilter_both_apply(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    set_oracle(root, "TEL-001", postfilter="MsisdnPrefix = '840010'")
    result = run(root, "TEL-001", "h1_2026", mode="emulated")
    columns, rows = golden_table("TEL-001", "h1_2026")
    prefix = columns.index("MsisdnPrefix")
    assert list(result.rows) == [row for row in rows if row[prefix] == "840010"]
    assert len(result.rows) == 6  # one per month of the first half


def test_a_case_without_a_filter_gets_every_row_of_the_view(demo: Path, tmp_path: Path) -> None:
    root = copy_project(demo, tmp_path / "project")
    set_case(root, "RET-001", "h1_2026", legacy_filter=None)
    result = run(root, "RET-001", "h1_2026", mode="emulated")
    # The estate holds only the first half of 2026, so all rows are the h1 rows.
    assert list(result.rows) == golden_table("RET-001", "h1_2026")[1]
