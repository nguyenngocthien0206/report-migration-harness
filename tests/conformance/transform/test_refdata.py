"""Reference data conformance (SPEC 33.3): the same table, whatever binding loads it.

Solved when: "Reference data loads identically with `plain_sql` and `dbt`". Every full transform
binding loads the synthetic tables of `refdata_fixtures.py`, twice, then again after rows, columns
and a type changed, without `--full-refresh`. The rows are compared with values written in Python.
The marts of TEL-003 on the test project `tests/fixtures/refdata/tel003` are compared with the
answer of the demo estate.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

import duckdb
import pytest
from estate_project import Done, Project, Results, parallel
from estate_support import built
from pattern_fixtures import CALENDAR_VIEW
from refdata_fixtures import (
    ACTIVE,
    CHANGED,
    COPY,
    EVERY_TYPE,
    FIRST,
    HOLIDAY_LIST,
    HOLIDAY_ROWS,
    MARK_LIST,
    READERS,
    UNREAD_LIST,
    RefTable,
    expected_rows,
    refdata_project,
    with_row,
)
from refdata_support import (
    BUILDS,
    CHANNEL_MAP,
    DAILY,
    GRAIN,
    base_map,
    land_recharges,
    marts,
    target_state,
)
from refdata_support import tel003 as tel003_project
from transform_fixtures import write_files
from transform_support import (
    TARGET,
    Relation,
    build,
    contract_columns,
    contract_problems,
    failed,
    first_choice,
    full_bindings,
    must_read,
    prefix,
    read,
    relation,
    row_hash,
    same_rows,
    schemas,
)

from estate.expected import report
from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
USABLE = [b for b in BINDINGS if INSTALLED[b]]
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
# One line that RDM-001 refuses, appended to the good ones.
INVALID: dict[str, tuple[str, ...]] = {
    "duplicate key": ("007", "", "", "", "", "", "", "", ""),
    "no integer": ("X", "", "", "", "1.0", "", "", "", ""),
    "more decimals than the scale": ("X", "", "0.00001", "", "", "", "", "", ""),
    "required null": ("", "a label", "", "", "", "", "", "", ""),
    "the word null": ("X", "NULL", "", "", "", "", "", "", ""),
}
# Loaded in every run, because a transform reads them.
TABLES = (FIRST, HOLIDAY_LIST, MARK_LIST)
SENTINEL = "not written by a build"


def put_sentinel(project: Project) -> None:
    """Fill the table of `dev` by hand, to see that a sandbox build leaves it alone."""
    path = project.root / TARGET
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as connection:
        connection.execute("create schema dev_ref")
        connection.execute(f"create table dev_ref.{FIRST.physical} as select '{SENTINEL}' as code")


# --- the runs -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Step:
    """One build, and what was in the target after it."""

    project: Project
    done: Done
    tables: dict[str, Relation | None]
    target: dict[str, list[str]]


@dataclass(frozen=True, slots=True)
class Tel003:
    """The test project of TEL-003 as one binding built it."""

    project: Project
    done: Done
    daily: Relation | None


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("refdata")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(scope="module")
def runs(folder: Path) -> Results[Any, Any]:
    """All runs side by side: the story and TEL-003 per binding, and the refused builds."""
    synthetic, demo = refdata_project(folder / "synthetic"), tel003_project(folder / "tel003")
    land_recharges(demo)

    def story(binding: str) -> dict[str, Step]:
        project = synthetic.copy(folder / f"story-{binding}")
        if binding != first_choice():
            put_sentinel(project)

        def step(root: Project) -> Step:
            done = build(root, *READERS, binding=binding)
            names = {t.id: t.relation(prefix(binding)) for t in (*TABLES, UNREAD_LIST)}
            names |= {name: relation(root, name, binding) for name in READERS}
            tables = {name: read(root, where) for name, where in names.items()}
            return Step(root, done, tables, target_state(root))

        def later() -> dict[str, Step]:
            write_files(project, CHANGED.files())
            changed = step(project)
            write_files(project, {f"{CHANGED.stem}.csv": with_row(CHANGED, ["007", *[""] * 9])})
            return {"changed": changed, "refused": step(project)}

        first = step(project)
        # Both go on from the first build, side by side.
        twin = project.copy(folder / f"again-{binding}")
        after = parallel({"again": lambda: {"again": step(twin)}, "later": later}, workers=2)
        return {"first": first, **after["again"], **after["later"]}

    def tel003(binding: str) -> Tel003:
        project = demo.copy(folder / f"tel003-{binding}")
        done = build(project, BUILDS[DAILY], binding=binding)
        return Tel003(project, done, read(project, relation(project, BUILDS[DAILY], binding)))

    def refused(binding: str, case: str) -> tuple[Done, set[str]]:
        project = synthetic.copy(folder / f"refused-{binding}-{case.replace(' ', '-')}")
        text = with_row(FIRST, INVALID[case])
        write_files(project, {f"{FIRST.stem}.csv": text})
        return build(project, *READERS, binding=binding), schemas(project)

    def one_name(binding: str) -> tuple[Done, set[str]]:
        """Two tables that would load under one name, each read by a transform."""
        project = synthetic.copy(folder / f"one-name-{binding}")
        write_files(project, replace(MARK_LIST, physical=FIRST.physical.upper()).files())
        return build(project, *READERS, binding=binding), schemas(project)

    jobs: dict[Any, Any] = {("story", b): partial(story, b) for b in USABLE}
    jobs |= {("tel003", b): partial(tel003, b) for b in USABLE}
    jobs |= {(b, case): partial(refused, b, case) for b in USABLE for case in INVALID}
    jobs |= {("one name", b): partial(one_name, b) for b in USABLE}
    return parallel(jobs, workers=10)


def step_of(runs: Any, binding: str, name: str) -> Step:
    found: Step = runs["story", binding][name]
    return found


def loaded(runs: Any, binding: str, step: str, name: str) -> Relation:
    found = step_of(runs, binding, step)
    table = found.tables[name]
    assert table is not None, f"{name} was not built: {found.done.text}"
    return table


# --- the tables ---------------------------------------------------------------------------------


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.physical)
@pytest.mark.parametrize("binding", PARAMS)
def test_reference_data_loads_the_values_of_the_csv(
    runs: Any, binding: str, table: RefTable
) -> None:
    """Every type, nulls, full scale, leading zeros, quotes, new lines and spaces, as written."""
    step_of(runs, binding, "first").done.ok()
    found = loaded(runs, binding, "first", table.id)
    assert same_rows(found.rows, table.expected()) == []


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.physical)
@pytest.mark.parametrize("binding", PARAMS)
def test_reference_data_has_the_column_types_of_its_contract(
    runs: Any, binding: str, table: RefTable
) -> None:
    # The contracts in the project are those of the last step that was built.
    project = step_of(runs, binding, "changed").project
    wanted = [(name, kind) for name, kind, _ in contract_columns(project, table.id)]
    shown = loaded(runs, binding, "changed", table.id).columns
    assert [(name, kind.replace(" ", "")) for name, kind in shown] == wanted


def test_reference_data_loads_identically_with_every_binding(runs: Any) -> None:
    if len(USABLE) < 2:
        pytest.skip(f"only {USABLE} installed")
    for name in ("first", "changed"):
        for table in TABLES:
            first, *others = [loaded(runs, b, name, table.id) for b in USABLE]
            assert first.rows
            for binding, other in zip(USABLE[1:], others, strict=True):
                assert other.columns == first.columns, (binding, name, table.id)
                assert other.hashes() == first.hashes(), (binding, name, table.id)


@pytest.mark.parametrize("binding", PARAMS)
def test_the_build_reports_each_table_it_read_once(runs: Any, binding: str) -> None:
    """Two transforms read one table, a calendar reads its holidays, nothing reads the last."""
    data = step_of(runs, binding, "first").done.ok()
    assert data["passed"] is True
    entries = data["refdata"]
    assert sorted(item["id"] for item in entries) == sorted(table.id for table in TABLES)
    rows = {table.id: len(table.rows) for table in TABLES}
    names = {t.id: t.relation(prefix(binding)) for t in TABLES}
    for item in entries:
        assert set(item) >= {"id", "relation", "rows", "passed", "checks"}
        assert (item["relation"], item["rows"]) == (names[item["id"]], rows[item["id"]])
        assert item["passed"] is True
        assert item["checks"], f"{item['id']}: no check was reported"
        assert all(check["passed"] for check in item["checks"])
    assert not rows.keys() & {item["id"] for item in data["transforms"]}
    assert step_of(runs, binding, "first").tables[UNREAD_LIST.id] is None


@pytest.mark.parametrize("name", [COPY, ACTIVE])
@pytest.mark.parametrize("binding", PARAMS)
def test_two_transforms_read_one_reference_table(runs: Any, binding: str, name: str) -> None:
    found = loaded(runs, binding, "first", name)
    assert same_rows(found.rows, expected_rows(name, FIRST)) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_a_calendar_reads_its_holidays_from_reference_data(runs: Any, binding: str) -> None:
    found = loaded(runs, binding, "first", CALENDAR_VIEW)
    named = {
        row["calendar_date"].isoformat(): row["holiday_name"]
        for row in found.rows
        if row["holiday_name"] is not None
    }
    assert named == HOLIDAY_ROWS
    assert len(found.rows) > len(named)


# --- the runs after the first -------------------------------------------------------------------


@pytest.mark.parametrize("binding", PARAMS)
def test_loading_twice_changes_nothing(runs: Any, binding: str) -> None:
    first, again = step_of(runs, binding, "first"), step_of(runs, binding, "again")
    assert again.done.ok()["passed"] is True
    assert loaded(runs, binding, "again", EVERY_TYPE).rows
    assert again.target == first.target


@pytest.mark.parametrize("binding", PARAMS)
def test_new_columns_types_and_removed_rows_need_no_full_refresh(runs: Any, binding: str) -> None:
    """The whole table is replaced: nothing of the old columns or rows is left."""
    assert step_of(runs, binding, "changed").done.ok()["passed"] is True
    found = loaded(runs, binding, "changed", EVERY_TYPE)
    assert found.names == [item["name"] for item in CHANGED.columns]
    assert same_rows(found.rows, CHANGED.expected()) == []
    for name in (COPY, ACTIVE):
        rows = loaded(runs, binding, "changed", name).rows
        assert same_rows(rows, expected_rows(name, CHANGED)) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_a_binding_loads_into_its_own_schemas_only(runs: Any, binding: str) -> None:
    """The preferred binding owns `dev_ref`; any other one leaves what is there alone."""
    step = step_of(runs, binding, "changed")
    step.done.ok()
    tables = {name for name in step.target if "." in name}
    mine = {name for name in tables if name.startswith(prefix(binding))}
    others = tables - mine
    assert FIRST.relation(prefix(binding)) in mine
    if binding == first_choice():
        assert others == set()
    else:
        assert others == {FIRST.relation("dev_")}
        kept = must_read(step.project, FIRST.relation("dev_"))
        assert kept.rows == [{"code": SENTINEL}]


# --- invalid data -------------------------------------------------------------------------------


@pytest.mark.parametrize("case", INVALID)
@pytest.mark.parametrize("binding", PARAMS)
def test_invalid_data_is_refused_before_anything_is_written(
    runs: Any, binding: str, case: str
) -> None:
    done, found = runs[binding, case]
    failed(done, 1, "every_type")
    assert not {name for name in found if name.startswith(("dev_", "sbx_"))}


@pytest.mark.parametrize("binding", PARAMS)
def test_two_tables_with_one_name_are_refused(runs: Any, binding: str) -> None:
    """Every binding refuses, before anything is written. None may overwrite the first table."""
    done, written = runs["one name", binding]
    assert done.code == 1
    assert "both build a table called" in done.out + done.err
    assert not written


@pytest.mark.parametrize("binding", PARAMS)
def test_invalid_data_keeps_what_the_last_build_wrote(runs: Any, binding: str) -> None:
    before, after = step_of(runs, binding, "changed"), step_of(runs, binding, "refused")
    before.done.ok()
    failed(after.done, 1, "every_type")
    assert after.target == before.target


# --- TEL-003 on the demo estate -----------------------------------------------------------------


@pytest.mark.parametrize("binding", PARAMS)
def test_tel_003_with_the_channel_map_gives_the_answer_of_the_demo(runs: Any, binding: str) -> None:
    """Unknown codes go to OTHER, and the day is the local one."""
    found: Tel003 = runs["tel003", binding]
    data = found.done.ok()
    assert [item["id"] for item in data["refdata"]] == [CHANNEL_MAP]
    assert found.daily is not None
    assert contract_problems(found.project, BUILDS[DAILY], found.daily) == []
    expected = [
        dict(zip(GRAIN[DAILY], key, strict=True)) | row
        for key, row in marts(base_map())[DAILY].items()
    ]
    assert same_rows(found.daily.rows, expected) == []
    answer = report(built(), "TEL-003", "h1_2026")
    shown = [row for row in found.daily.rows if row["recharge_date"].year == 2026]
    names = ("recharge_date", "channel", "recharge_count", "amount_vnd")
    assert len(shown) == len(answer.rows) > 0
    assert {tuple(row[name] for name in names) for row in shown} == set(answer.rows)


# --- the suite itself ---------------------------------------------------------------------------


def test_the_tables_hold_every_case_of_the_suite() -> None:
    """Otherwise the comparisons above could pass on harmless data."""
    rows = FIRST.expected()
    for name in rows[0]:
        nulls = [row for row in rows if row[name] is None]
        assert bool(nulls) == (name != "code"), name
    labels = [row["label"] for row in rows if row["label"] is not None]
    for part in ("\n", '"', ",", "ẻ", "{{"):
        assert any(part in label for label in labels), part
    assert any(label != label.strip() for label in labels)
    codes = {row["code"] for row in rows}
    assert {"007", "7", "7 "} <= codes
    assert len(codes) == len(rows)
    assert {row_hash(row) for row in rows if row["is_active"]} != {row_hash(row) for row in rows}
    assert len(CHANGED.rows) < len(FIRST.rows)
