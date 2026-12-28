"""The numbers of a report, computed on the reference engine (SPEC 40.2, conformance rule 1).

The expected numbers are in `tests/conformance/report/report_expected.py`, by hand. A total of a
ratio is the ratio of the totals: the pivot of TEL-001 shows it that way, and adding up the ARPU of
the months would give a number that nobody ever saw.
"""

from __future__ import annotations

import datetime as dt
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "report"))

from report_expected import CHOICES, EXPECTED, at, equal, problems  # noqa: E402
from report_support import (  # noqa: E402
    PORT,
    RELATION,
    Spec,
    block,
    compiled,
    create_mart,
    run,
    shown,
)

from harness.core.report.compute import compute, key_text, same  # noqa: E402
from harness.core.report.models import View  # noqa: E402
from harness.errors import CheckFailedError, HarnessError  # noqa: E402
from harness.interfaces import QueryResult  # noqa: E402

PIVOT = "overview/by_store"


@pytest.fixture(scope="module", params=sorted(CHOICES))
def choice(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture(scope="module")
def views(choice: str) -> dict[str, View]:
    return shown(parameters=CHOICES[choice])


@pytest.mark.parametrize("path", sorted(EXPECTED["default"]))
def test_every_block_shows_the_numbers_worked_out_by_hand(
    path: str, choice: str, views: dict[str, View]
) -> None:
    assert problems(views[path].cells, EXPECTED[choice][path]) == []


def test_no_block_is_left_without_a_view(views: dict[str, View]) -> None:
    assert set(views) == {*EXPECTED["default"], "overview/intro"}


# --- totals -------------------------------------------------------------------------------------


def test_the_total_of_a_ratio_is_the_ratio_of_the_totals() -> None:
    cells = shown()[PIVOT].cells
    days = ("2026-01-31", "2026-02-28")
    months = [cells[(at(store="Hà Nội", sold_on=day), "margin")] for day in days]
    total = cells[(at(store="Hà Nội"), "margin")]
    assert equal(total, Fraction("1400.50") / 760)
    added = sum((Decimal(str(value)) for value in months), Decimal(0))
    assert not equal(total, added), "the ratios were added up"
    assert not equal(total, added / 2), "the ratios were averaged"


@pytest.mark.parametrize(
    ("rows", "columns", "wanted"),
    [
        (False, False, set()),
        (True, False, {"store"}),
        (False, True, {"sold_on"}),
        (True, True, {"store", "sold_on", ""}),
    ],
)
def test_totals_are_shown_only_where_the_spec_asks_for_them(
    rows: bool, columns: bool, wanted: set[str]
) -> None:
    """`rows` adds one per row, `columns` one per column, and both add the grand total."""

    def change(spec: Spec) -> None:
        block(spec, PIVOT)["totals"] = {"rows": rows, "columns": columns}

    places = {place for place, _ in shown(change)[PIVOT].cells}
    found = {"".join(name for name, _ in place) for place in places if len(place) < 2}
    assert found == wanted


def test_a_pivot_without_columns_has_a_grand_total_once() -> None:
    def change(spec: Spec) -> None:
        block(spec, PIVOT)["columns"] = []

    cells = shown(change)[PIVOT].cells
    assert cells[((), "quantity")] == 17
    assert cells[(at(store="Hà Nội"), "quantity")] == 14
    assert len(cells) == 3 * (3 + 1), "three stores and one total, three values each"


# --- nulls, zero and empty ------------------------------------------------------------------------


def test_a_null_is_no_zero_and_a_zero_is_shown() -> None:
    cells = shown()[PIVOT].cells
    assert cells[(at(store="Cần Thơ"), "revenue")] is None
    assert cells[(at(store="Cần Thơ"), "quantity")] == 0


def test_a_ratio_without_a_divisor_is_empty_and_no_error() -> None:
    cells = shown(parameters=CHOICES["other"])[PIVOT].cells
    assert cells[(at(store="Hà Nội", sold_on="2026-03-31"), "margin")] is None


def test_an_average_and_a_count_leave_nulls_out() -> None:
    def change(spec: Spec) -> None:
        block(spec, PIVOT)["values"] = [
            {"field": "revenue", "aggregation": "avg"},
            {"field": "channel", "aggregation": "count"},
        ]

    cells = shown(change)[PIVOT].cells
    assert equal(cells[((), "revenue")], Fraction("1150.25") / 3), "3 of the 4 are known"
    assert cells[((), "channel")] == 3
    assert cells[(at(store="Cần Thơ"), "channel")] == 0


def test_an_empty_dataset_gives_empty_blocks() -> None:
    found = shown()
    for path in ("details/empty_table", "details/empty_pivot"):
        assert (found[path].down, dict(found[path].cells)) == ((), {})
        assert found[path].fields, "the reader still sees which columns there are"
    assert found["overview/unsold"].cells[((), "quantity")] is None


def test_the_smallest_and_largest_are_those_of_numbers_not_of_text() -> None:
    def change(spec: Spec) -> None:
        block(spec, PIVOT)["values"] = [
            {"field": "revenue", "aggregation": "min"},
            {"field": "quantity", "aggregation": "max"},
        ]

    cells = shown(change)[PIVOT].cells
    assert cells[((), "revenue")] == Decimal("-250.25")
    assert cells[((), "quantity")] == 10, "as text, 4 is larger than 10"


# --- `none` ---------------------------------------------------------------------------------------


def test_none_shows_the_only_row() -> None:
    def change(spec: Spec) -> None:
        block(spec, "overview/by_day")["aggregation"] = "none"

    cells = shown(change)["overview/by_day"].cells
    assert cells[(at(store="Hà Nội", sold_on="2026-01-31"), "revenue")] == Decimal("1000.50")


@pytest.mark.parametrize("path", ["overview/by_day", "overview/total_revenue", "details/line"])
def test_none_with_two_rows_in_one_cell_is_refused(path: str) -> None:
    def change(spec: Spec) -> None:
        found = block(spec, path)
        found["aggregation"] = "none"
        found.pop("series", None)

    with pytest.raises(CheckFailedError, match="without an aggregation"):
        shown(change)


def test_none_in_a_pivot_does_not_get_away_with_a_total_of_two_rows() -> None:
    def change(spec: Spec) -> None:
        block(spec, PIVOT)["values"] = [{"field": "quantity", "aggregation": "none"}]

    with pytest.raises(CheckFailedError, match="quantity"):
        shown(change)


# --- order and text -------------------------------------------------------------------------------


def test_rows_columns_and_series_stand_in_a_stable_order() -> None:
    found = shown()
    assert [key for (key,) in found[PIVOT].down] == ["Cần Thơ", "Hà Nội", "Đà Nẵng"]
    assert [key_text(key) for (key,) in found[PIVOT].across] == ["2026-01-31", "2026-02-28"]
    assert [key_text(key) for (key,) in found["overview/by_day"].across] == [
        "2026-01-31",
        "2026-02-28",
    ]


def test_numbers_are_ordered_as_numbers() -> None:
    assert [int(str(key).partition(".")[0]) for (key,) in shown()["details/points"].down] == [
        0,
        100,
        160,
        600,
    ]


def test_the_order_of_the_rows_in_the_mart_changes_nothing() -> None:
    turned = [
        f"create table turned as select * from {RELATION} order by revenue desc nulls first",  # noqa: S608
        f"delete from {RELATION}",  # noqa: S608
        f"insert into {RELATION} select * from turned",  # noqa: S608
    ]
    first, second = run(compiled()), run(compiled(), turned)
    assert first.datasets == second.datasets
    assert first.views == second.views


def test_an_order_and_a_limit_of_the_spec_are_kept() -> None:
    def change(spec: Spec) -> None:
        spec["datasets"][0]["select"] += "order by quantity desc\nlimit 2"

    rows = run(compiled(change)).datasets["sales"]
    assert [row["quantity"] for row in rows.records()] == [10, 4]


def test_accents_and_a_missing_key_are_kept_apart() -> None:
    def change(spec: Spec) -> None:
        block(spec, PIVOT)["rows"] = ["channel"]

    found = shown(change)[PIVOT]
    assert [key for (key,) in found.down] == ["Cửa hàng", "Trực tuyến", None], "null comes last"


def test_an_empty_text_and_a_null_key_are_not_mixed_up() -> None:
    """Both look the same to the reader, and their numbers would fall into one cell."""

    def change(spec: Spec) -> None:
        block(spec, PIVOT)["rows"] = ["channel"]

    text = [f"update {RELATION} set channel = '' where store = 'Đà Nẵng'"]  # noqa: S608
    with pytest.raises(CheckFailedError, match="empty text"):
        shown(change, extra=text)


def test_a_sum_over_text_is_refused() -> None:
    def change(spec: Spec) -> None:
        block(spec, "overview/total_revenue")["value"] = "store"

    with pytest.raises(CheckFailedError, match="no number"):
        shown(change)


# --- parameters and size --------------------------------------------------------------------------


def test_a_value_that_the_report_does_not_offer_is_refused() -> None:
    with pytest.raises(CheckFailedError, match="2026-02-27") as error:
        shown(parameters={"until": "2026-02-27"})
    assert "2026-02-28" in str(error.value), "the message says what is offered"


def test_a_filter_of_a_pivot_reads_the_parameter() -> None:
    def change(spec: Spec) -> None:
        block(spec, "details/shops")["filters"] = ["quantity > :min_quantity"]

    cells = shown(change, {"min_quantity": 3})["details/shops"].cells
    assert {key for (_, key), *_ in [place for place, _ in cells if place]} == {"Hà Nội"}


def test_a_dataset_with_too_many_rows_is_refused_and_never_cut_off() -> None:
    import duckdb

    job = compiled()
    with duckdb.connect() as connection:
        create_mart(connection)

        def query(sql: str) -> QueryResult:
            cursor = connection.execute(sql)
            names = tuple(str(item[0]) for item in cursor.description or ())
            return QueryResult(names, tuple(cursor.fetchmany(1)), truncated=True)

        with pytest.raises(CheckFailedError, match="more than"):
            compute(job, query)


# --- what counts as the same ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (Decimal("1.10"), 1.1),
        (512800000.12, Decimal("512800000.12")),
        (0.1 + 0.2, Decimal("0.3")),
        (Decimal(1) / 3, 1 / 3),
        (dt.date(2026, 2, 28), dt.datetime(2026, 2, 28)),
        (dt.date(2026, 2, 28), "2026-02-28"),
        ("Đà Nẵng", "Đà Nẵng"),
        (None, None),
    ],
)
def test_the_same_value_in_another_type_is_the_same(left: Any, right: Any) -> None:
    assert same(left, right)
    assert same(right, left)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (Decimal("1000.50"), Decimal("1000.51")),
        (123456789012345, 123456789012347),
        (Decimal("-250.25"), Decimal("250.25")),
        (0, None),
        (Decimal("0.0001"), 0),
        ("Đà Nẵng", "Da Nang"),
        (dt.date(2026, 2, 28), dt.date(2026, 3, 1)),
        (dt.datetime(2026, 2, 28, 1), dt.date(2026, 2, 28)),
        (True, 1),
    ],
)
def test_another_value_is_not_the_same(left: Any, right: Any) -> None:
    assert not same(left, right)
    assert not same(right, left)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), Decimal("NaN")])
def test_a_value_that_is_no_finite_number_is_never_the_same_as_a_number(value: Any) -> None:
    """A quotient of a mart may be one. The check must say so, not stop with a decimal error."""
    assert not same(value, 1)
    assert not same(1, value)


@pytest.mark.parametrize("bad", ["'nan'::double", "'inf'::double"])
@pytest.mark.parametrize("aggregation", ["sum", "avg", "max", "none"])
def test_a_value_that_is_no_finite_number_does_not_crash_a_report(
    aggregation: str, bad: str
) -> None:
    """The report is refused with a typed error, or shows the cell as empty."""

    def change(spec: Spec) -> None:
        block(spec, "details/line").update(y="revenue", aggregation=aggregation)
        block(spec, "details/line")["dataset"] = "one_row"
        select = "select store, revenue from sample_sales where cost = 600"
        spec["datasets"].append({"name": "one_row", "from": PORT, "select": select})

    extra = [
        f"alter table {RELATION} alter revenue type double",
        f"update {RELATION} set revenue = {bad} where cost = 600",  # noqa: S608
    ]
    try:
        (found,) = shown(change, extra=extra)["details/line"].cells.values()
    except HarnessError:
        return
    assert found is None, "a reader sees NaN or an infinity"
