"""Schema evolution policy is honoured (SPEC 12): three changes, three policies, every binding.

A policy of one kind must not act on another kind, so each case says `fail` for the other two.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SALES,
    Load,
    Row,
    error_text,
    full_bindings,
    ingest,
    make_optional,
    own_columns,
    sales_rows,
    set_policy,
    unchanged,
)

BINDINGS = full_bindings("database")
CHANGED = {11, 12, 13}
# Three orders change after the first load, so that every run has rows to write.
TOUCH_ORDERS = (
    "update dbo.SalesOrder set AmountVND = AmountVND + 1,"
    " ModifiedAt = timestamp '2026-07-05 08:00:00' where OrderID in (11, 12, 13)"
)


def without(column: str) -> list[str]:
    """Drop a column, also one that holds the primary key."""
    return [
        f"create table dbo.Copy as select * exclude ({column}) from dbo.SalesOrder",  # noqa: S608
        "drop table dbo.SalesOrder",
        "alter table dbo.Copy rename to SalesOrder",
    ]


ADD = [
    "alter table dbo.SalesOrder add column SalesChannel varchar",
    TOUCH_ORDERS,
    "update dbo.SalesOrder set SalesChannel = 'ONLINE' where OrderID in (11, 12)",
]
WIDER = ["alter table dbo.SalesOrder alter CustomerID type bigint", TOUCH_ORDERS]
TEXT = ["alter table dbo.SalesOrder alter CustomerID type varchar", TOUCH_ORDERS]
TOO_WIDE = [
    "alter table dbo.SalesOrder alter AmountVND type decimal(20,4)",
    TOUCH_ORDERS,
    "update dbo.SalesOrder set AmountVND = 10.1234 where OrderID = 12",
]
NO_NUMBER = [*TEXT, "update dbo.SalesOrder set CustomerID = 'nobody' where OrderID = 12"]
DROP = [*without("Status"), TOUCH_ORDERS]


@dataclass(frozen=True, slots=True)
class Case:
    """A change at the source under one policy. `column` is what the report must name."""

    kind: str
    policy: str
    statements: list[str]
    column: str
    code: int = 0


CASES = {
    "add allow": Case("add_columns", "allow", ADD, "SalesChannel"),
    "add ignore": Case("add_columns", "ignore", ADD, "SalesChannel"),
    "add fail": Case("add_columns", "fail", ADD, "SalesChannel", 1),
    "type allow": Case("type_change", "allow", WIDER, "CustomerID"),
    "type allow, landing too small": Case("type_change", "allow", TOO_WIDE, "AmountVND", 1),
    "type ignore": Case("type_change", "ignore", TEXT, "CustomerID"),
    "type ignore, value does not fit": Case("type_change", "ignore", NO_NUMBER, "CustomerID", 1),
    "type fail": Case("type_change", "fail", WIDER, "CustomerID", 1),
    "drop allow": Case("drop_columns", "allow", DROP, "Status"),
    "drop ignore": Case("drop_columns", "ignore", DROP, "Status"),
    "drop fail": Case("drop_columns", "fail", DROP, "Status", 1),
    # These three are never optional, whatever the policy says.
    "required dropped": Case("drop_columns", "allow", without("RegionCode"), "RegionCode", 1),
    "key dropped": Case("drop_columns", "allow", without("OrderID"), "OrderID", 1),
    "cursor dropped": Case("drop_columns", "ignore", without("ModifiedAt"), "ModifiedAt", 1),
}
GOES_ON = [name for name, case in CASES.items() if case.code == 0]
STOPS = [name for name, case in CASES.items() if case.code == 1]


@dataclass(frozen=True, slots=True)
class Outcome:
    load: Load
    rerun: Load | None
    project: Project


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Results[str, tuple[Project, Load]]:
    """The first load, with a status that may be null: a required column cannot be dropped."""
    pristine = create(tmp_path_factory.mktemp("evolution") / "pristine")
    make_optional(pristine, SALES, "Status", "status")

    def load(binding: str) -> tuple[Project, Load]:
        project = pristine.copy(pristine.root.with_name(f"loaded-{binding}"))
        return project, ingest(project, SALES, binding)

    return parallel({b: (lambda b=b: load(b)) for b in BINDINGS})


@pytest.fixture(scope="module")
def outcomes(
    loaded: Results[str, tuple[Project, Load]], tmp_path_factory: pytest.TempPathFactory
) -> Results[tuple[str, str], Outcome]:
    folder = tmp_path_factory.mktemp("cases")

    def run(name: str, binding: str) -> Outcome:
        case = CASES[name]
        project = loaded[binding][0].copy(folder / f"{list(CASES).index(name)}-{binding}")
        set_policy(project, SALES, **{case.kind: case.policy})
        project.sql(*case.statements)
        load = ingest(project, SALES, binding)
        again = name in ("add allow", "drop allow")
        return Outcome(load, ingest(project, SALES, binding) if again else None, project)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in CASES for b in BINDINGS})


each_binding = pytest.mark.parametrize("binding", BINDINGS)


def by_key(load: Load) -> dict[int, Row]:
    return {row["order_id"]: row for row in load.table.only(load.table.columns)}


@each_binding
@pytest.mark.parametrize("name", STOPS)
def test_a_refused_change_stops_before_anything_is_written(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
    name: str,
) -> None:
    load = outcomes[name, binding].load
    error_text(load, CASES[name].column)
    unchanged(loaded[binding][1], load)


@each_binding
@pytest.mark.parametrize("name", GOES_ON)
def test_an_accepted_change_loads_the_changed_rows_and_is_reported(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    case, data = CASES[name], outcomes[name, binding].load.done.ok()
    shown = [(item["change"], item["column"], item["policy"]) for item in data["schema_changes"]]
    assert shown == [(case.kind, case.column, case.policy)]
    assert data["rows"]["loaded"] == len(CHANGED)
    assert data["reconciliation"]["passed"]
    if case.policy == "ignore":
        assert any(case.column in warning for warning in data["warnings"])


@each_binding
@pytest.mark.parametrize("name", GOES_ON)
def test_unchanged_rows_keep_their_values(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
    name: str,
) -> None:
    """Also those on the watermark, which every incremental run reads again."""
    before, after = by_key(loaded[binding][1]), by_key(outcomes[name, binding].load)
    assert before.keys() == after.keys()
    names = list(COLUMNS[SALES])
    moved = {k for k in before if any(before[k][n] != after[k][n] for n in names)}
    assert moved == CHANGED


@each_binding
def test_allow_adds_the_new_column_as_nullable(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    outcome = outcomes["add allow", binding]
    table = outcome.load.table
    assert table.columns["sales_channel"] == ("VARCHAR", True)
    filled = {row["order_id"]: row["sales_channel"] for row in table.rows if row["sales_channel"]}
    assert filled == {11: "ONLINE", 12: "ONLINE"}
    assert outcome.rerun is not None
    assert outcome.rerun.rows == 0


@each_binding
def test_ignore_leaves_the_new_column_out(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    columns = outcomes["add ignore", binding].load.table.columns
    assert columns.keys() - own_columns(binding) == COLUMNS[SALES].keys()


@each_binding
@pytest.mark.parametrize("name", ["type allow", "type ignore"])
def test_a_changed_type_lands_in_the_old_one(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    outcome = outcomes[name, binding]
    assert outcome.load.table.columns["customer_id"] == ("BIGINT", False)
    source = {
        row["order_id"]: int(row["customer_id"])
        for row in sales_rows(outcome.project, "OrderID", "CustomerID")
    }
    assert {k: row["customer_id"] for k, row in by_key(outcome.load).items()} == source


@each_binding
@pytest.mark.parametrize("name", ["drop allow", "drop ignore"])
def test_a_dropped_column_stays_and_new_rows_are_null(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    outcome = outcomes[name, binding]
    assert outcome.load.table.columns["status"] == ("VARCHAR", True)
    empty = {key for key, row in by_key(outcome.load).items() if row["status"] is None}
    assert empty == CHANGED
    if outcome.rerun is not None:
        assert outcome.rerun.rows == 0


@pytest.mark.parametrize("name", GOES_ON)
def test_bindings_give_the_same_result(
    outcomes: Results[tuple[str, str], Outcome], name: str
) -> None:
    def view(binding: str) -> tuple[Any, ...]:
        load = outcomes[name, binding].load
        names = sorted(load.table.columns.keys() - own_columns(binding))
        shape = {column: load.table.columns[column] for column in names}
        return shape, load.table.only(names), load.done.data["schema_changes"]

    views = [view(binding) for binding in BINDINGS]
    assert all(other == views[0] for other in views)


@each_binding
def test_drift_of_the_demo_is_loaded_with_the_next_day(
    loaded: Results[str, tuple[Project, Load]],
    tmp_path_factory: pytest.TempPathFactory,
    binding: str,
) -> None:
    """`mutate --drift` adds a column and widens a type at once; new orders use the column."""
    project = loaded[binding][0].copy(tmp_path_factory.mktemp("drift") / binding)
    set_policy(project, SALES, add_columns="allow", type_change="allow")
    project.mutate("--drift")
    project.mutate()
    load = ingest(project, SALES, binding)
    assert load.rows == 28
    assert load.table.only(COLUMNS[SALES]) == sales_rows(project)
    channels = [row["sales_channel"] for row in load.table.rows]
    assert (channels.count("ONLINE"), channels.count(None)) == (20, 2340)
    changes = {(i["change"], i["column"]) for i in load.done.data["schema_changes"]}
    assert changes == {("add_columns", "SalesChannel"), ("type_change", "CustomerID")}
