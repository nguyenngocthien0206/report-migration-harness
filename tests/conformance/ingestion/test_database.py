"""Conformance of database ingestion (SPEC 12): every scenario with every full binding.

Solved when: the suite is green for every source type with both bindings, including the incremental
run after `harness demo mutate`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from estate_project import Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SALES,
    Load,
    edit_column,
    error_text,
    first_choice,
    full_bindings,
    ingest,
    ordered,
    own_columns,
    relation,
    sales_rows,
    set_load,
    set_policy,
    unchanged,
)

from estate.data import build

BINDINGS = full_bindings("database")
LAST = "(select max(ModifiedAt) from dbo.SalesOrder)"
# The estate has several orders on the watermark, so `>=` alone must not load them again.
INSERT = (
    "insert into dbo.SalesOrder values ({id}, timestamp '2026-07-04 10:00:00', 'DN ', 5, 11000.50,"
    " 'P', {at}, false)"
)

type Story = dict[str, Load]
type Outcome = tuple[Story, list[dict[str, Any]]]
"""Loads by step, and the rows of the source at the end."""


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("database") / "pristine")


@pytest.fixture(scope="module")
def loaded(pristine: Project) -> Results[str, tuple[Project, Load]]:
    """One project per binding after the first load."""

    def load(binding: str) -> tuple[Project, Load]:
        project = pristine.copy(pristine.root.with_name(f"loaded-{binding}"))
        return project, ingest(project, SALES, binding)

    return parallel({b: (lambda b=b: load(b)) for b in BINDINGS})


def incremental(project: Project, binding: str) -> Story:
    """Nothing new, then a day of changes, then rows exactly on the watermark."""
    story = {"rerun": ingest(project, SALES, binding)}
    project.mutate()
    story["mutated"] = ingest(project, SALES, binding)
    story["again"] = ingest(project, SALES, binding)
    project.sql(
        "update dbo.SalesOrder set Status = 'P' where OrderID = (select min(OrderID)"
        " from dbo.SalesOrder where ModifiedAt = (select max(ModifiedAt) from dbo.SalesOrder))",
        INSERT.format(id=800_000_001, at=LAST),
    )
    story["boundary"] = ingest(project, SALES, binding)
    return story


def append(project: Project, binding: str) -> Story:
    """The same cursor, but rows are only added."""
    set_load(project, SALES, strategy="append")
    late = [
        INSERT.format(id=800_000_000 + n, at=f"timestamp '2026-07-04 11:00:0{n}'") for n in (1, 2)
    ]
    project.sql(*late)
    return {"appended": ingest(project, SALES, binding)}


def replace(project: Project, binding: str) -> Story:
    """A full load also finds old rows, and forgets rows that the source has lost."""
    set_load(project, SALES, mode="full", strategy="replace", cursor=None)
    project.mutate("--gap")
    project.sql("delete from dbo.SalesOrder where OrderID = 7")
    return {"replaced": ingest(project, SALES, binding)}


def bad_value(project: Project, binding: str) -> Story:
    """The last of three changed orders does not fit, so the first two must not stay."""
    set_policy(project, SALES, type_change="ignore")
    project.sql(
        "alter table dbo.SalesOrder alter CustomerID type varchar",
        "update dbo.SalesOrder set Status = 'C', ModifiedAt = timestamp '2026-07-05 08:00:00'"
        " where OrderID in (1, 2)",
        "update dbo.SalesOrder set CustomerID = 'many', ModifiedAt = timestamp"
        " '2026-07-05 09:00:00' where OrderID = 3",
    )
    story = {"broken": ingest(project, SALES, binding)}
    project.sql("update dbo.SalesOrder set CustomerID = '17' where OrderID = 3")
    story["fixed"] = ingest(project, SALES, binding)
    return story


def no_source(project: Project, binding: str) -> Story:
    """The source cannot be reached for one run."""
    file = project.root / ".local/legacy/salesdb.duckdb"
    file.rename(file.with_suffix(".away"))
    story = {"broken": ingest(project, SALES, binding)}
    assert not file.exists(), "an empty source was created"
    file.with_suffix(".away").rename(file)
    story["fixed"] = ingest(project, SALES, binding)
    return story


def broken_key(statement: str) -> Callable[[Project, str], Story]:
    """A source without a primary key, with a key that is not one."""

    def scenario(project: Project, binding: str) -> Story:
        project.sql(
            "create table dbo.Copy as select * from dbo.SalesOrder",
            "drop table dbo.SalesOrder",
            "alter table dbo.Copy rename to SalesOrder",
            statement,
        )
        return {"broken": ingest(project, SALES, binding)}

    return scenario


SCENARIOS: dict[str, Callable[[Project, str], Story]] = {
    "incremental": incremental,
    "append": append,
    "replace": replace,
    "bad value": bad_value,
    "no source": no_source,
    # Two new rows with one key, which landing does not have yet.
    "duplicate key": broken_key(
        "insert into dbo.SalesOrder select * replace (700000001 as OrderID, timestamp"
        " '2026-07-04 11:00:00' as ModifiedAt) from dbo.SalesOrder where OrderID in (4, 5)"
    ),
    "null key": broken_key(INSERT.format(id="null", at="timestamp '2026-07-04 11:00:00'")),
}


@pytest.fixture(scope="module")
def outcomes(
    loaded: Results[str, tuple[Project, Load]], pristine: Project
) -> Results[tuple[str, str], Outcome]:
    def run(name: str, binding: str) -> Outcome:
        base, _ = loaded[binding]
        project = base.copy(pristine.root.with_name(f"{name.replace(' ', '-')}-{binding}"))
        story = SCENARIOS[name](project, binding)
        return story, sales_rows(project)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in SCENARIOS for b in BINDINGS})


each_binding = pytest.mark.parametrize("binding", BINDINGS)


# --- full load ------------------------------------------------------------------------------------


@each_binding
def test_full_load_equals_the_estate(
    loaded: Results[str, tuple[Project, Load]], pristine: Project, binding: str
) -> None:
    """Value by value: `char(3)` keeps its space, money its cents, times their milliseconds."""
    _, load = loaded[binding]
    source = build(scale=1).rows("SalesDB", "SalesOrder")
    assert load.rows == len(source) == len(load.table.rows)
    shown = load.table.only(COLUMNS[SALES])
    assert shown == ordered(
        [dict(zip(COLUMNS[SALES], row.values(), strict=True)) for row in source]
    )
    assert {row["region_code"] for row in shown} == {"HN ", "HCM", "DN "}


@each_binding
def test_landing_matches_the_contract(
    loaded: Results[str, tuple[Project, Load]], binding: str
) -> None:
    _, load = loaded[binding]
    columns = load.table.columns
    assert {name: columns.get(name) for name in COLUMNS[SALES]} == COLUMNS[SALES]
    assert columns.keys() - COLUMNS[SALES].keys() <= own_columns(binding)


def test_bindings_land_the_same_table(loaded: Results[str, tuple[Project, Load]]) -> None:
    tables = [loaded[binding][1].table for binding in BINDINGS]
    first = tables[0].only(COLUMNS[SALES])
    assert first
    assert all(table.only(COLUMNS[SALES]) == first for table in tables)


@each_binding
def test_the_run_reports_what_it_did(
    loaded: Results[str, tuple[Project, Load]], binding: str
) -> None:
    project, load = loaded[binding]
    data = load.done.ok()
    head = {name: data[name] for name in ("spec", "binding", "platform", "env", "status", "files")}
    assert head == {
        "spec": SALES,
        "binding": binding,
        "platform": "duckdb",
        "env": "dev",
        "status": "ok",
        "files": [],
    }
    assert data["build"] == f"build/ingestion/{binding}/duckdb/{SALES}"
    assert any((project.root / data["build"]).rglob("*"))
    assert data["schema_changes"] == []
    checks = {check["check"]: check["passed"] for check in data["quality"]}
    assert checks == dict.fromkeys(("row_count_vs_source", "pk_unique", "not_null_pk"), True)


def test_two_bindings_share_a_project_without_mixing(pristine: Project) -> None:
    """The preferred binding owns the `dev` schema. A comparison never touches it."""
    project = pristine.copy(pristine.root.with_name("shared"))
    loads = {binding: ingest(project, SALES, binding) for binding in BINDINGS}
    assert len({relation(project, SALES, binding, "database") for binding in BINDINGS}) == len(
        BINDINGS
    )
    assert {load.rows for load in loads.values()} == {2340}
    default = project.json("ingest", "run", SALES)
    assert default.ok()["binding"] == first_choice("database")
    assert default.ok()["relation"] == "dev_landing_salesdb.sales_order"
    assert default.ok()["rows"]["loaded"] == 0


# --- incremental ----------------------------------------------------------------------------------


@each_binding
@pytest.mark.parametrize("step", ["rerun", "again"])
def test_rerun_loads_nothing(
    outcomes: Results[tuple[str, str], Outcome], binding: str, step: str
) -> None:
    story, _ = outcomes["incremental", binding]
    assert story[step].rows == 0
    assert len(story[step].table.rows) == {"rerun": 2340, "again": 2360}[step]


@each_binding
def test_incremental_after_mutate_loads_exactly_the_changed_orders(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
) -> None:
    """20 new, 5 cancelled and 3 soft-deleted orders (`demo/README.md`)."""
    before = {row["order_id"]: row for row in loaded[binding][1].table.only(COLUMNS[SALES])}
    load = outcomes["incremental", binding][0]["mutated"]
    after = {row["order_id"]: row for row in load.table.only(COLUMNS[SALES])}
    assert load.rows == 28
    assert len(after.keys() - before.keys()) == 20
    changed = {key for key in before if after[key] != before[key]}
    assert changed == set(range(1, 9))
    assert {after[key]["status"] for key in range(1, 6)} == {"C"}


@each_binding
def test_soft_deletes_are_flagged_and_stay(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    rows = outcomes["incremental", binding][0]["mutated"].table.rows
    flagged = {row["order_id"]: row["is_deleted"] for row in rows}
    assert [flagged[key] for key in (6, 7, 8)] == [True, True, True]


@each_binding
@pytest.mark.parametrize("step", ["mutated", "boundary"])
def test_merge_keeps_the_key_unique(
    outcomes: Results[tuple[str, str], Outcome], binding: str, step: str
) -> None:
    rows = outcomes["incremental", binding][0][step].table.rows
    assert len({row["order_id"] for row in rows}) == len(rows)


@each_binding
def test_rows_on_the_watermark_are_picked_up(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    """A new and a changed row with the very timestamp that was loaded last."""
    story, source = outcomes["incremental", binding]
    assert story["boundary"].rows == 2
    assert story["boundary"].table.only(COLUMNS[SALES]) == source


# --- other modes ----------------------------------------------------------------------------------


@each_binding
def test_append_only_adds_rows(outcomes: Results[tuple[str, str], Outcome], binding: str) -> None:
    story, source = outcomes["append", binding]
    assert story["appended"].rows == 2
    assert story["appended"].table.only(COLUMNS[SALES]) == source


@each_binding
def test_replace_gives_the_source_as_it_is_now(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    """Old rows that an incremental load misses are in, and the row that is gone is out."""
    story, source = outcomes["replace", binding]
    assert story["replaced"].table.only(COLUMNS[SALES]) == source
    assert len(source) == 2340 + 5 - 1
    assert len([row for row in source if row["order_id"] == 7]) == 0


@each_binding
def test_an_excluded_column_never_lands(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"excluded-{binding}"))
    set_load(project, SALES, columns={"include": "all", "exclude": ["CustomerID"]})
    edit_column(project, "land.sales.sales_order", "customer_id", None)
    load = ingest(project, SALES, binding)
    kept = [name for name in COLUMNS[SALES] if name != "customer_id"]
    assert load.table.columns.keys() - own_columns(binding) == set(kept)
    assert load.table.only(kept) == ordered(
        [{name: row[name] for name in kept} for row in sales_rows(project)]
    )


# --- failures -------------------------------------------------------------------------------------


@each_binding
@pytest.mark.parametrize(
    ("scenario", "code", "words", "rows"),
    [("bad value", 1, ["CustomerID"], 3), ("no source", 3, ["salesdb"], 0)],
)
def test_a_failed_run_changes_nothing_and_the_next_one_completes(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
    scenario: str,
    code: int,
    words: list[str],
    rows: int,
) -> None:
    story, source = outcomes[scenario, binding]
    error_text(story["broken"], *words, code=code)
    unchanged(loaded[binding][1], story["broken"])
    assert story["fixed"].rows == rows
    shown = [row | {"customer_id": str(row["customer_id"])} for row in source]
    landed = story["fixed"].table.only(COLUMNS[SALES])
    assert [row | {"customer_id": str(row["customer_id"])} for row in landed] == shown


@each_binding
@pytest.mark.parametrize("scenario", ["duplicate key", "null key"])
def test_a_source_with_a_broken_key_is_refused(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
    scenario: str,
) -> None:
    story, _ = outcomes[scenario, binding]
    error_text(story["broken"])
    unchanged(loaded[binding][1], story["broken"])


@pytest.mark.parametrize(
    ("arguments", "code"),
    [
        (["ing.salesdb.nothing"], 2),
        ([SALES, "--binding", "nosuch"], 2),
        ([SALES, "--binding", first_choice("file")], 2),
        ([SALES, "--env", "prod"], 2),
        ([SALES, "--env", "nosuch"], 2),
    ],
)
def test_wrong_usage_stops_before_anything_is_written(
    pristine: Project, arguments: list[str], code: int
) -> None:
    done = pristine.json("ingest", "run", *arguments)
    assert done.code == code, done.text
    assert done.data["error"]["message"]
    assert not (pristine.root / ".local/target.duckdb").exists()
