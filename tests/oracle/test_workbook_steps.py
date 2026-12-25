"""What a workbook does after SQL: it removes repeated rows and computes columns of its own.

Solved when (`marketing-pack`): "`uv run harness verify MKT-001` and `MKT-002` pass". The macro of
MKT-002 removes duplicates by `OrderID` (`legacy.oracle.deduplicate`), and the workbook of MKT-001
computes `SpendVND` and `ROAS` (`parity.measures` with a `legacy_expr` and no oracle column). The
answers are the golden files of the demo estate: `<case>.oracle.csv` is what SQL returned,
`<case>.report.csv` what people read.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import oracle_fixtures
import pytest
from oracle_support import (
    LEGACY_GOLDEN,
    change_parity,
    copy_project,
    golden_table,
    harness,
    migration,
    read_csv,
    result_types,
    run,
    set_oracle,
    sha256_file,
    typed_value,
)

from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import QueryResult

built = oracle_fixtures.built
demo = oracle_fixtures.demo

ORDERS = ("h1_2026", "feb_boundary")
MONTHS = {"jun_2026": "2026-06", "feb_2026": "2026-02"}


@pytest.fixture
def root(demo: Path, tmp_path: Path) -> Path:
    return copy_project(demo, tmp_path / "project")


# --- deduplicate ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def unique(demo: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """MKT-002 with the step of its macro."""
    root = copy_project(demo, tmp_path_factory.mktemp("oracle-deduplicate") / "project")
    set_oracle(root, "MKT-002", deduplicate=["OrderID"])
    return root


def once_each(case: str) -> list[tuple[Any, ...]]:
    """The golden rows of MKT-002, each once. The demo repeats rows as a whole."""
    _, rows = golden_table("MKT-002", case)
    found = list(dict.fromkeys(rows))
    assert len(found) < len(rows), "the estate has no duplicate in this case"
    assert len({row[0] for row in found}) == len(found), "an order has two different rows"
    return found


@pytest.mark.parametrize("case", ORDERS)
def test_one_row_per_order_is_left(unique: Path, case: str) -> None:
    result = run(unique, "MKT-002", case, mode="emulated")
    columns, _ = golden_table("MKT-002", case)
    assert result.columns == columns
    assert list(result.rows) == once_each(case)


@pytest.mark.parametrize("case", ORDERS)
def test_what_is_left_adds_up_to_the_pivot_that_people_read(unique: Path, case: str) -> None:
    result = run(unique, "MKT-002", case, mode="emulated")
    channel, revenue = (result.columns.index(name) for name in ("Channel", "RevenueVND"))
    orders = Counter(row[channel] for row in result.rows)
    totals = {
        name: sum((row[revenue] for row in result.rows if row[channel] == name), Decimal(0))
        for name in orders
    }
    _, rows = read_csv(LEGACY_GOLDEN / "MKT-002" / f"{case}.report.csv")
    assert {name: (orders[name], totals[name]) for name in orders} == {
        name: (int(count), Decimal(amount)) for name, count, amount in rows
    }


def test_without_the_field_every_row_stays(demo: Path) -> None:
    assert list(run(demo, "MKT-002", "h1_2026").rows) == golden_table("MKT-002", "h1_2026")[1]


def snapshot_of(root: Path, rows: Sequence[Sequence[str]], case: str = "h1_2026") -> None:
    """Give MKT-002 a snapshot with these rows, as text, and the step of its macro."""
    header, _ = read_csv(LEGACY_GOLDEN / "MKT-002" / f"{case}.oracle.csv")
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([header, *rows])
    path = migration(root, "MKT-002") / "legacy" / "snapshot" / "orders.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(out.getvalue(), encoding="utf-8")
    set_oracle(
        root,
        "MKT-002",
        mode="snapshot",
        snapshot="legacy/snapshot/orders.csv",
        sha256=sha256_file(path),
        deduplicate=["OrderID"],
    )


class Server:
    """A legacy server that answers every query with the golden rows of the first half of 2026."""

    name, layer, version = "golden", "connectors", "0"
    dialect, read_only = "tsql", True

    def query(self, sql: str, params: Any = None, *, max_rows: int) -> QueryResult:
        columns, rows = golden_table("MKT-002", "h1_2026")
        assert len(rows) <= max_rows
        return QueryResult(columns, tuple(rows))

    def close(self) -> None:
        """Nothing is open."""


@pytest.mark.parametrize("mode", ["snapshot", "live"])
def test_repeated_rows_are_removed_in_every_mode(root: Path, mode: str) -> None:
    _, rows = read_csv(LEGACY_GOLDEN / "MKT-002" / "h1_2026.oracle.csv")
    snapshot_of(root, rows)
    connector: Any = Server() if mode == "live" else None
    result = run(root, "MKT-002", "h1_2026", mode=mode, connector=connector)
    assert result.mode == mode
    assert list(result.rows) == once_each("h1_2026")


def test_repeated_rows_are_looked_for_in_the_workbook_too(root: Path) -> None:
    """The pasted data has six months per region, so a region alone is no key of it."""
    set_oracle(root, "RET-001", deduplicate=["ReportMonth", "Region"])
    assert len(run(root, "RET-001", None, mode="workbook_snapshot").rows) == 18
    set_oracle(root, "RET-001", deduplicate=["Region"])
    with pytest.raises(CheckFailedError):
        run(root, "RET-001", None, mode="workbook_snapshot")


def test_no_filter_hides_a_row_that_differs(root: Path) -> None:
    """A region has a row in each month. Whether the case or the postfilter chooses February, the
    macro saw them all, so nobody knows which one it kept."""
    set_oracle(root, "RET-001", deduplicate=["Region"])
    with pytest.raises(CheckFailedError):
        run(root, "RET-001", "feb_boundary", mode="emulated")
    set_oracle(root, "RET-001", postfilter="ReportMonth = '2026-02'")
    with pytest.raises(CheckFailedError):
        run(root, "RET-001", "h1_2026", mode="emulated")


def test_an_order_on_both_sides_of_the_edge_of_a_case_is_refused(root: Path) -> None:
    january, february = (("WEB-000001", day, "SEARCH", "653000") for day in EDGE)
    snapshot_of(root, [january, february])
    for case in ("h1_2026", "feb_boundary"):
        with pytest.raises(CheckFailedError, match="WEB-000001"):
            run(root, "MKT-002", case)


EDGE = ("2026-01-31", "2026-02-01")
ROW = ("WEB-000001", "2026-06-15", "SEARCH", "653000")
OTHERS = {
    "date": ("WEB-000001", "2026-06-16", "SEARCH", "653000"),
    "channel": ("WEB-000001", "2026-06-15", "SOCIAL", "653000"),
    "revenue": ("WEB-000001", "2026-06-15", "SEARCH", "653000.01"),
    "no channel": ("WEB-000001", "2026-06-15", "", "653000"),
}


@pytest.mark.parametrize("other", OTHERS)
@pytest.mark.parametrize("first", [True, False], ids=["first", "second"])
def test_rows_of_one_order_that_differ_are_refused_and_the_order_is_named(
    root: Path, other: str, first: bool
) -> None:
    """Nobody can tell which one Excel kept: the order of the rows of a view is not fixed."""
    pair = [ROW, OTHERS[other]]
    clean = ("WEB-000002", "2026-06-15", "SEARCH", "1017000")
    snapshot_of(root, [clean, *(pair if first else pair[::-1])])
    done = harness(root, "oracle", "run", "MKT-002", "--case", "h1_2026")
    assert done.code == 1, done.text
    assert "WEB-000001" in done.message
    assert "WEB-000002" not in done.message
    assert not list((root / "build").rglob("h1_2026.csv")), "a refused oracle writes no answer"


def test_a_difference_is_found_before_an_expression_hides_it(root: Path) -> None:
    snapshot_of(root, [ROW, OTHERS["revenue"]])

    def change(parity: Any) -> None:
        parity["measures"]["RevenueVND"]["legacy_expr"] = "round(RevenueVND, 0)"

    change_parity(root, "MKT-002", change)
    with pytest.raises(CheckFailedError):
        run(root, "MKT-002", "h1_2026")


def test_a_key_of_two_columns(root: Path) -> None:
    """Every column of the key counts, not only the first."""
    snapshot_of(root, [ROW, ROW, OTHERS["channel"]])
    set_oracle(root, "MKT-002", deduplicate=["OrderID", "Channel"])
    found = run(root, "MKT-002", "h1_2026").rows
    assert [(row[0], row[2]) for row in found] == [
        ("WEB-000001", "SEARCH"),
        ("WEB-000001", "SOCIAL"),
    ]


def test_a_key_that_the_oracle_does_not_return_is_a_usage_error(root: Path) -> None:
    """`VisitorID` is a column of the table, not of the view."""
    set_oracle(root, "MKT-002", deduplicate=["OrderID", "VisitorID"])
    done = harness(root, "oracle", "run", "MKT-002", "--case", "h1_2026")
    assert done.code == 2, done.text
    assert "VisitorID" in done.message
    with pytest.raises(ConfigError):
        run(root, "MKT-002", "h1_2026")


@pytest.mark.parametrize("value", [[], "OrderID", [""]], ids=str)
def test_the_field_is_a_list_with_a_column(root: Path, value: Any) -> None:
    set_oracle(root, "MKT-002", deduplicate=value)
    done = harness(root, "oracle", "run", "MKT-002", "--case", "h1_2026")
    assert done.code == 2, done.text
    assert "deduplicate" in done.message


# --- measures that the workbook computes ----------------------------------------------------------


def rate(month: str) -> Decimal:
    """The rate of the sheet `Ty gia`: the dong for a dollar on the first day of the month."""
    from estate_support import built as estate

    from estate.expected_marketing import rates

    return rates(estate())[month]


SPEND = (
    "round(SpendUSD * case SpendMonth when '2026-02' then {feb} when '2026-06' then {jun} end, 2)"
)


def computes(root: Path, **measures: str | None) -> None:
    """Add measures to MKT-001: name -> `legacy_expr`, or None for a measure without one."""

    def change(parity: Any) -> None:
        for name, expression in measures.items():
            rule: dict[str, Any] = {"column": name.lower(), "abs_tolerance": 0}
            parity["measures"][name] = rule | (
                {"legacy_expr": expression} if expression is not None else {}
            )

    change_parity(root, "MKT-001", change)


@pytest.fixture(scope="module")
def spend() -> str:
    """`SpendVND` as canonical SQL."""
    return SPEND.format(feb=rate("2026-02"), jun=rate("2026-06"))


@pytest.fixture(scope="module")
def computed(demo: Path, spend: str, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """MKT-001 with the two columns of its workbook."""
    root = copy_project(demo, tmp_path_factory.mktemp("oracle-computed") / "project")
    computes(root, SpendVND=spend, ROAS=f"round(safe_divide(RevenueVND, {spend}), 4)")
    return root


def by_campaign(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> dict[str, dict[str, Any]]:
    """The rows by campaign; numbers as decimals without their scale."""
    found = {}
    for row in rows:
        values = {
            name: value
            if value is None or isinstance(value, str)
            else Decimal(str(value)).normalize() + 0
            for name, value in zip(columns, row, strict=True)
        }
        found[str(values["CampaignCode"])] = values
    assert len(found) == len(rows)
    return found


@pytest.mark.parametrize("case", MONTHS)
def test_computed_measures_equal_what_people_read(computed: Path, case: str) -> None:
    result = run(computed, "MKT-001", case, mode="emulated")
    columns, rows = golden_table("MKT-001", case, "report")
    assert set(columns) - set(result_types("MKT-001")) == {"SpendVND", "ROAS"}
    assert result.columns == columns
    assert by_campaign(result.columns, result.rows) == by_campaign(columns, rows)


def test_a_computed_measure_without_a_value_is_null(computed: Path) -> None:
    """A campaign without spend has no ROAS; 0 would be a wrong answer."""
    result = run(computed, "MKT-001", "jun_2026", mode="emulated")
    found = by_campaign(result.columns, result.rows)
    assert found["CP001"]["SpendVND"] == 0
    assert found["CP001"]["ROAS"] is None


def test_the_oracle_command_writes_the_computed_measures(computed: Path) -> None:
    done = harness(computed, "oracle", "run", "MKT-001", "--case", "feb_2026").ok()
    header, rows = read_csv(computed / done["cases"][0]["file"])
    _, golden = read_csv(LEGACY_GOLDEN / "MKT-001" / "feb_2026.report.csv")
    assert header[-2:] == ["SpendVND", "ROAS"]
    at = header.index("SpendVND")
    assert {(row[1], Decimal(row[at])) for row in rows} == {
        (row[1], Decimal(row[-2])) for row in golden
    }


def test_an_expression_reads_the_columns_as_the_legacy_returned_them(
    root: Path, spend: str
) -> None:
    """Another measure's own expression does not reach it."""
    computes(root, SpendVND=spend, SpendUSD="SpendUSD * 0")
    result = run(root, "MKT-001", "feb_2026", mode="emulated")
    found = by_campaign(result.columns, result.rows)
    assert found["CP001"]["SpendUSD"] == 0
    assert found["CP001"]["SpendVND"] == typed_value("24028816.95", "decimal(38,2)")


@pytest.mark.parametrize(
    ("expression", "named"),
    [
        ("safe_divide(RevenueVND, SpendVND)", "SpendVND"),  # computed too, so no oracle column
        ("RevenueVND / Rate", "Rate"),
        ("isnull(RevenueVND, 0)", "isnull"),
    ],
)
def test_an_expression_that_reads_something_else_is_a_usage_error(
    root: Path, spend: str, expression: str, named: str
) -> None:
    computes(root, SpendVND=spend, ROAS=expression)
    done = harness(root, "oracle", "run", "MKT-001", "--case", "feb_2026")
    assert done.code == 2, done.text
    assert named in done.message


def test_computed_measures_and_unique_rows_go_together(unique: Path, tmp_path: Path) -> None:
    root = copy_project(unique, tmp_path / "both")

    def change(parity: Any) -> None:
        parity["measures"]["RevenueKVND"] = {
            "column": "revenue_kvnd",
            "legacy_expr": "RevenueVND / 1000",
        }

    change_parity(root, "MKT-002", change)
    result = run(root, "MKT-002", "h1_2026", mode="emulated")
    assert result.columns == (*golden_table("MKT-002", "h1_2026")[0], "RevenueKVND")
    assert [row[:-1] for row in result.rows] == once_each("h1_2026")
    assert all(Decimal(str(row[-1])) * 1000 == row[-2] for row in result.rows)
