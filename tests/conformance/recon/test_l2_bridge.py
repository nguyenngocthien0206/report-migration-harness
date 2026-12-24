"""L2: the bridge explains staging against mart to the last dong (SPEC 25.1, 25.2).

Solved when: "An L2 bridge explains the difference between staging and mart totals (cancelled and
deleted orders) exactly". Left totals and contributions are worked out in Python from the rows of
the demo estate. Six orders are both cancelled and deleted: they count once, in the first item.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from recon_support import (
    BOTH,
    BY_HAND,
    INPUT_CONTRACT,
    L2,
    MART,
    SALES,
    Line,
    broken,
    by_key,
    column,
    copy_of,
    edit_by_hand,
    execute,
    failing,
    ids,
    key_of,
    loaded,
    months,
    near,
    no_breaks,
    number,
    of_partition,
    one_recon,
    orders,
    query,
    ran,
    recon,
    recon_project,
    unit,
    waterfall,
)

MEASURES = ("net_revenue", "order_count")
MARCH = key_of({"report_month": "2026-03"})
WHOLE = key_of({})
# An order that counts, whose status becomes unknown in the null cases.
UNKNOWN = next(row for row in orders() if row["id"] == 20)


def drop_item(index: int) -> Callable[[Project], None]:
    def change(project: Project) -> None:
        edit_by_hand(project, lambda data: data["bridge"].pop(index))

    return change


def wrong_direction(project: Project) -> None:
    edit_by_hand(project, lambda data: data["bridge"][0].update(expected="increases"))


def swap_items(project: Project) -> None:
    edit_by_hand(project, lambda data: data["bridge"].reverse())


def mart_sql(*statements: str) -> Callable[[Project], None]:
    return lambda project: execute(project, *(text.format(t=MART) for text in statements))


def unknown_status(project: Project) -> None:
    """A status code that staging cannot decode: it becomes null, and the mart drops the row."""

    def optional(data: Any) -> None:
        column(data, "order_status")["required"] = False

    project.edit(INPUT_CONTRACT, optional)
    execute(project, "update dev_landing_salesdb.sales_order set status = 'X' where order_id = 20")
    project.json("transform", "build").ok()


def negative_deleted(project: Project) -> None:
    execute(
        project,
        "update dev_landing_salesdb.sales_order set amount_vnd = -amount_vnd where is_deleted",
    )
    project.json("transform", "build").ok()


def unknown_status_explained(project: Project) -> None:
    unknown_status(project)
    predicate = "order_status = 'cancelled' or order_status is null"
    edit_by_hand(project, lambda data: data["bridge"][0].update(predicate=predicate))


CASES: dict[str, Callable[[Project], None]] = {
    "as built": lambda project: None,
    "no cancelled item": drop_item(0),
    "no deleted item": drop_item(1),
    "wrong direction": wrong_direction,
    "negative deleted orders": negative_deleted,
    "swapped items": swap_items,
    "mart value changed": mart_sql(
        "update {t} set net_revenue = net_revenue + 7"
        " where report_month = '2026-03' and region = 'HN'"
    ),
    "mart count changed": mart_sql(
        "update {t} set order_count = order_count - 1"
        " where report_month = '2026-03' and region = 'HN'"
    ),
    "values that cancel out": mart_sql(
        "update {t} set net_revenue = net_revenue + 1000 where report_month = '2026-03'"
        " and region = 'HN'",
        "update {t} set net_revenue = net_revenue - 1000 where report_month = '2026-04'"
        " and region = 'HN'",
    ),
    "mart month gone": mart_sql("delete from {t} where report_month = '2026-03'"),
    "unknown status": unknown_status,
    "unknown status explained": unknown_status_explained,
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Results[str, tuple[Project, Done]]:
    pristine = loaded(recon_project(tmp_path_factory.mktemp("recon-l2") / "pristine"))

    def run(name: str) -> tuple[Project, Done]:
        project = copy_of(pristine, name.replace(" ", "-"))
        CASES[name](project)
        return project, recon(project, "--level", "L2")

    return parallel({name: (lambda name=name: run(name)) for name in CASES})


type Runs = Results[str, tuple[Project, Done]]


def document(runs: Runs, name: str, code: int) -> dict[str, Any]:
    data = ran(runs[name][1], code)
    assert ids(data) == sorted([L2, BY_HAND])
    return data


def measure_lines(data: dict[str, Any], name: str) -> list[Line]:
    """Every line of a measure. L2 lists them all, failing or not."""
    return [line for line in one_recon(data, name)["lines"] if line["measure"] in MEASURES]


def mart_total(project: Project, line: Line) -> Fraction:
    """The mart side, read from the table."""
    where = " and ".join(f"{key} = '{value}'" for key, value in line["partition"].items())
    ((found,),) = query(
        project,
        f"select sum({line['measure']}) from {MART} where {where}",  # noqa: S608
    )
    return Fraction(found)


def unexplained(runs: Runs, name: str, bridged: tuple[str, ...]) -> None:
    """Every month fails with exactly what the items that are left do not explain."""
    project, _ = runs[name]
    lines = measure_lines(document(runs, name, 1), BY_HAND)
    assert len(lines) == len(months()) * len(MEASURES)
    for line in lines:
        rows = of_partition(orders(), line["partition"])
        left, taken = waterfall(rows, line["measure"], bridged)
        rest = mart_total(project, line) - left - sum(taken, Fraction(0))
        assert near(line["unexplained"], rest, line), line
        assert line["passed"] == (abs(rest) <= number(line["tolerance"])), line
        if line["measure"] == "order_count":
            gone = [r for r in rows if any(r[item] for item in BOTH)]
            explained = [r for r in rows if any(r[item] for item in bridged)]
            assert line["unexplained"] == str(len(explained) - len(gone)), line


# --- everything ties out ------------------------------------------------------------------------


@pytest.mark.parametrize("name", [L2, BY_HAND])
def test_the_bridge_explains_the_difference_exactly(runs: Runs, name: str) -> None:
    project, _ = runs["as built"]
    data = document(runs, "as built", 0)
    lines = measure_lines(data, name)
    grain = {tuple(sorted(line["partition"])) for line in lines}
    assert len(grain) == 1
    assert next(iter(grain)) == ("report_month",) if name == BY_HAND else grain
    assert {line["partition"]["report_month"] for line in lines} == set(months())
    assert {line["measure"] for line in lines} == set(MEASURES)
    for line in lines:
        left, taken = waterfall(of_partition(orders(), line["partition"]), line["measure"])
        assert near(line["left"], left, line), line
        assert [len(line["bridge"])] == [len(BOTH)]
        for item, value in zip(line["bridge"], taken, strict=True):
            found = near(item["contribution"], value, line, line)
            assert found, (line["partition"], item, float(value))
            assert item["passed"]
        assert number(line["right"]) == mart_total(project, line)
        if line["measure"] == "order_count":
            assert line["unexplained"] == "0", line


def test_an_order_that_is_cancelled_and_deleted_counts_once(runs: Runs) -> None:
    """Rows of each item, on the months that have such orders."""
    lines = by_key(measure_lines(document(runs, "as built", 0), BY_HAND))
    twice = {row["report_month"] for row in orders() if row["cancelled"] and row["deleted"]}
    assert len(twice) == 4, "the estate has no such orders any more"
    for month in twice:
        rows = of_partition(orders(), {"report_month": month})
        first, second = lines[key_of({"report_month": month}), "order_count"]["bridge"]
        assert first["rows"] == sum(row["cancelled"] for row in rows)
        assert second["rows"] == sum(row["deleted"] and not row["cancelled"] for row in rows)


def test_the_first_item_takes_the_rows_that_match_two(runs: Runs) -> None:
    """With the items swapped, deleted comes first and takes them. The total stays the same."""
    data = document(runs, "swapped items", 0)
    for line in measure_lines(data, BY_HAND):
        rows = of_partition(orders(), line["partition"])
        _, taken = waterfall(rows, line["measure"], ("deleted", "cancelled"))
        shown = [(item["name"], item["contribution"]) for item in line["bridge"]]
        assert [name for name, _ in shown] == ["deleted_orders", "cancelled_orders"]
        for (_, text), value in zip(shown, taken, strict=True):
            assert near(text, value, line, line), line


def test_the_generated_and_the_hand_written_recon_agree(runs: Runs) -> None:
    """Item by item and month by month, whatever other keys the generated grain has."""
    data = document(runs, "as built", 0)
    by_hand = by_key(measure_lines(data, BY_HAND))
    for month in months():
        for measure in MEASURES:
            parts = [
                line
                for line in measure_lines(data, L2)
                if line["measure"] == measure and line["partition"]["report_month"] == month
            ]
            other = by_hand[key_of({"report_month": month}), measure]
            whole = sum((number(x["left"]) for x in parts), Fraction(0))
            assert near(other["left"], whole, other, *parts)
            for index, item in enumerate(other["bridge"]):
                total = sum((number(x["bridge"][index]["contribution"]) for x in parts), Fraction())
                rounded = [x for x in (other, *parts) for _ in range(2)]
                assert near(item["contribution"], total, *rounded), (month, measure, item["name"])


def test_a_tied_out_mart_makes_no_break(runs: Runs) -> None:
    project, _ = runs["as built"]
    data = document(runs, "as built", 0)
    assert no_breaks(data)
    assert broken(project) == {}
    (partitions,) = [x for x in one_recon(data, BY_HAND)["lines"] if x["measure"] == "partitions"]
    assert (partitions["left"], partitions["right"]) == (str(len(months())),) * 2


# --- it does not ----------------------------------------------------------------------------------


def test_without_the_cancelled_item_the_rest_is_unexplained(runs: Runs) -> None:
    unexplained(runs, "no cancelled item", ("deleted",))


def test_without_the_deleted_item_the_rest_is_unexplained(runs: Runs) -> None:
    unexplained(runs, "no deleted item", ("cancelled",))


def money_lines(data: dict[str, Any]) -> list[Line]:
    return [line for line in measure_lines(data, BY_HAND) if line["measure"] == "net_revenue"]


def test_an_item_in_the_wrong_direction_fails(runs: Runs) -> None:
    """The numbers still tie out: only the direction shows that the explanation is wrong.

    Checked on the money. A count goes down whenever rows are left out, also for an item that
    `increases` a total because its amounts are negative.
    """
    data = document(runs, "wrong direction", 1)
    for line in money_lines(data):
        assert not line["passed"], line
        assert abs(number(line["unexplained"])) <= number(line["tolerance"])
        assert [item["passed"] for item in line["bridge"]] == [False, True]
    assert one_recon(data, L2)["passed"], "the generated recon was not changed"


def test_an_item_that_should_reduce_but_increases_fails(runs: Runs) -> None:
    """Deleted orders with negative amounts: leaving them out makes the total bigger."""
    data = document(runs, "negative deleted orders", 1)
    for line in money_lines(data):
        assert not line["passed"], line
        assert abs(number(line["unexplained"])) <= number(line["tolerance"])
        assert number(line["bridge"][1]["contribution"]) > 0
        assert [item["passed"] for item in line["bridge"]] == [True, False]


@pytest.mark.parametrize(
    ("case", "measure", "change"),
    [("mart value changed", "net_revenue", 7), ("mart count changed", "order_count", -1)],
)
@pytest.mark.parametrize("name", [L2, BY_HAND])
def test_a_changed_mart_row_fails_for_its_partition_only(
    runs: Runs, name: str, case: str, measure: str, change: int
) -> None:
    lines = failing(document(runs, case, 1), name)
    ((where, what),) = lines
    line = lines[where, what]
    assert what == measure
    assert line["partition"]["report_month"] == "2026-03"
    assert line["partition"].get("region", "HN") == "HN"
    before = by_key(measure_lines(document(runs, "as built", 0), name))[where, what]
    assert number(line["unexplained"]) - number(before["unexplained"]) == change
    record = broken(runs[case][0])
    assert record[where, what]["unexplained"] == line["unexplained"]


def test_changes_that_cancel_out_over_the_table_fail_in_both_months(runs: Runs) -> None:
    lines = failing(document(runs, "values that cancel out", 1), BY_HAND)
    assert set(lines) == {
        (key_of({"report_month": month}), "net_revenue") for month in ("2026-03", "2026-04")
    }


def test_a_month_that_the_mart_lacks_has_no_right_side(runs: Runs) -> None:
    lines = failing(document(runs, "mart month gone", 1), BY_HAND)
    assert set(lines) == {(MARCH, measure) for measure in MEASURES} | {(WHOLE, "partitions")}
    for measure in MEASURES:
        assert lines[MARCH, measure]["right"] is None
        assert lines[MARCH, measure]["left"] is not None
    count = lines[WHOLE, "partitions"]
    assert (count["left"], count["right"]) == (str(len(months())), str(len(months()) - 1))


# --- three-valued logic -------------------------------------------------------------------------


def test_the_generated_bridge_explains_a_null_that_the_mart_filter_drops(runs: Runs) -> None:
    """`status <> 'cancelled'` is unknown for null, so the mart leaves the row out."""
    data = document(runs, "unknown status", 1)  # red because of the hand-written one
    assert one_recon(data, L2)["passed"], failing(data, L2)
    before = by_key(measure_lines(document(runs, "as built", 0), L2))
    for key, line in by_key(measure_lines(data, L2)).items():
        old = before[key]
        extra = number(line["bridge"][0]["contribution"]) - number(old["bridge"][0]["contribution"])
        here = line["partition"]["report_month"] == UNKNOWN["report_month"] and (
            line["partition"].get("region", UNKNOWN["region"]) == UNKNOWN["region"]
        )
        value = UNKNOWN["net"] if line["measure"] == "net_revenue" else Fraction(1)
        allowed = Fraction(1, 500) + unit(line) + unit(old)
        assert abs(extra + (value if here else 0)) <= allowed, (key, float(extra))
        assert near(line["left"], number(old["left"]), line, old)


def test_a_predicate_that_is_unknown_explains_nothing(runs: Runs) -> None:
    """`order_status = 'cancelled'` does not match null, so the order stays unexplained."""
    lines = failing(document(runs, "unknown status", 1), BY_HAND)
    month = key_of({"report_month": UNKNOWN["report_month"]})
    assert set(lines) == {(month, measure) for measure in MEASURES}
    assert lines[month, "order_count"]["unexplained"] == "-1"
    rounding = number(
        by_key(measure_lines(document(runs, "as built", 0), BY_HAND))[month, "net_revenue"][
            "unexplained"
        ]
    )
    rest = number(lines[month, "net_revenue"]["unexplained"])
    assert abs(rest + UNKNOWN["net"] - rounding) <= 1  # the mart rounds another total now


def test_a_predicate_that_names_the_null_explains_it(runs: Runs) -> None:
    assert one_recon(document(runs, "unknown status explained", 0), BY_HAND)["passed"]


# --- a hand-written recon with the generated id -------------------------------------------------


def test_a_hand_written_recon_replaces_the_generated_one(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Same id: the file of the project runs, with its own grain and tolerances (SPEC 25.2)."""
    project = recon_project(tmp_path_factory.mktemp("recon-l2-override") / "project")
    edit_by_hand(project, lambda data: data.update(id=L2))
    project.json("ingest", "run", SALES).ok()
    project.json("transform", "build").ok()
    data = ran(recon(project, "--level", "L2"), 0)
    assert ids(data) == [L2]
    found = one_recon(data, L2)
    assert found["severity"] == "critical"
    assert {tuple(line["partition"]) for line in measure_lines(data, L2)} == {("report_month",)}
