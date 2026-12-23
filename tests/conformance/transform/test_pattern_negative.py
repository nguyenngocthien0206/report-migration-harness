"""Pattern runs that must be refused, with every full binding (SPEC 32).

A relation that keeps its rows cannot be built again from the source, so a run that would spoil it
must stop before it writes: after every refused run the whole target is as it was. A bridge or a
calendar is built whole, so there it is enough that the build fails at the right check.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import duckdb
import pytest
from estate_project import Done, Project, Results, parallel
from pattern_fixtures import (
    BANDS,
    BRIDGE,
    CALENDAR,
    CALENDAR_VIEW,
    HISTORIES,
    HOLIDAYS,
    SCD1,
    SCD2,
    SCD2_PAIR,
    SOURCES,
    STATEFUL,
    add_bands,
    pattern_project,
    source_table,
    write_source,
)
from pattern_story import NEW_YEAR, STORY, Row
from transform_fixtures import column
from transform_support import (
    TARGET,
    build,
    contract_file,
    edit_transform,
    failed,
    full_bindings,
    output_contract,
    read,
    relation,
    sql_file,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
LOAD, CHANGE = STORY[0], STORY[1]


@dataclass(frozen=True, slots=True)
class Scenario:
    """How to break a loaded copy, and how the next run must fail."""

    transform: str
    change: Callable[[Project], None]
    code: int
    words: tuple[str, ...]
    check: str | None = None  # the check that fails after a relation was built whole
    built: bool = False  # the transform may leave its relation behind


# --- keys ---------------------------------------------------------------------------------------


def source_of(name: str) -> str:
    return "pattern_pair" if name == SCD2_PAIR else "pattern_item"


def add_row(name: str, change: Row) -> Callable[[Project], None]:
    """Add a row to the source that differs from its first one in some columns."""

    def broken(project: Project) -> None:
        source = source_of(name)
        rows: list[Row] = CHANGE.sources[source]
        write_source(project, source, [*rows, rows[0] | change])

    return broken


def twice(name: str) -> Callable[[Project], None]:
    """The same key with another tracked value, which none of the two rows is wrong about."""
    return add_row(name, {"label": "again"} if name == SCD2_PAIR else {"region": "XX"})


def without_key(name: str) -> Callable[[Project], None]:
    return add_row(name, {"part_b": None} if name == SCD2_PAIR else {"item_id": None})


def without_value(name: str) -> Callable[[Project], None]:
    """A new key with a null in a required column. Once written, it would fail every later run."""
    if name == SCD2_PAIR:
        return add_row(name, {"part_a": "new", "label": None})
    return add_row(name, {"item_id": 99_999, "region": None})


def keys_equal_once_rounded(project: Project) -> None:
    """0.501 and 0.499 are two keys in the SELECT and one key, 0.50, in the relation."""
    add_bands(project)
    shares("0.501", "0.499")(project)


# --- contracts and specs ------------------------------------------------------------------------


def edit_contract(name: str, change: Callable[[Any], None]) -> Callable[[Project], None]:
    def edit(project: Project) -> None:
        project.edit(contract_file(project, output_contract(project, name)), change)

    return edit


def another_column(name: str) -> Callable[[Project], None]:
    """The contract and the SQL agree on a new column, which the relation does not have."""

    def add(data: Any) -> None:
        data["schema"][0]["properties"].insert(1, column("source_name", "string"))

    def broken(project: Project) -> None:
        edit_contract(name, add)(project)
        path = sql_file(project, name)
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("\nfrom ", ",\n    'crm' as source_name\nfrom "), "utf-8")

    return broken


def another_type(data: Any) -> None:
    (amount,) = [p for p in data["schema"][0]["properties"] if p["name"] == "amount"]
    amount["physicalType"] = "decimal(18,4)"


def sql_gives_valid_from(project: Project) -> None:
    path = sql_file(project, SCD2)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("\nfrom ", ",\n    changed_at as valid_from\nfrom "), "utf-8")


def unknown_calendar_column(data: Any) -> None:
    data["schema"][0]["properties"].append(column("lunar_month", "integer"))


def without_calendar_date(data: Any) -> None:
    properties = data["schema"][0]["properties"]
    data["schema"][0]["properties"] = [p for p in properties if p["name"] != "calendar_date"]


def holidays_without_a_name(project: Project) -> None:
    def drop(data: Any) -> None:
        data["schema"][0]["properties"].pop()

    project.edit(contract_file(project, HOLIDAYS), drop)


def set_field(name: str, field: str, value: Any) -> Callable[[Project], None]:
    def change(data: Any) -> None:
        data[field] = value

    return lambda project: edit_transform(project, name, change)


def shares(*weights: str) -> Callable[[Project], None]:
    """Account 7 shared by some people, next to an account that is right."""
    rows = [
        {"account_id": 7, "person_id": number, "share": Decimal(weight)}
        for number, weight in enumerate(weights, 1)
    ]
    right = {"account_id": 1, "person_id": 1, "share": Decimal(1)}
    return lambda project: write_source(project, "pattern_share", [right, *rows])


SCENARIOS: dict[str, Scenario] = {
    **{
        f"{name.rsplit('.', 1)[1]}_{what}": Scenario(name, change(name), code, words)
        for name in STATEFUL
        for what, change, code, words in (
            ("key_twice", twice, 1, ("more than once",)),
            ("key_is_null", without_key, 1, ("null",)),
            ("required_value_is_null", without_value, 1, ("null", "requires")),
            ("contract_has_another_column", another_column, 1, ("--full-refresh",)),
        )
    },
    **{
        f"share_band_{name}_keys_equal_once_rounded": Scenario(
            transform, keys_equal_once_rounded, 1, ("more than once",)
        )
        for name, transform in BANDS.items()
    },
    "contract_has_another_type": Scenario(
        SCD1, edit_contract(SCD1, another_type), 1, ("--full-refresh",)
    ),
    "sql_gives_a_column_of_the_pattern": Scenario(SCD2, sql_gives_valid_from, 1, ("valid_from",)),
    "history_is_a_view": Scenario(
        SCD2, set_field(SCD2, "materialization", "view"), 2, ("not valid",)
    ),
    "calendar_has_an_unknown_column": Scenario(
        CALENDAR, edit_contract(CALENDAR, unknown_calendar_column), 2, ("lunar_month",)
    ),
    "calendar_without_its_date": Scenario(
        CALENDAR_VIEW, edit_contract(CALENDAR_VIEW, without_calendar_date), 2, ("calendar_date",)
    ),
    "holidays_without_a_name": Scenario(CALENDAR, holidays_without_a_name, 2, ("holiday_name",)),
    # 2027-01-01 is there twice: dropping one row in silence would hide an error in the list.
    "holiday_twice": Scenario(
        CALENDAR,
        lambda project: write_source(
            project, "pattern_holiday", [*NEW_YEAR, NEW_YEAR[1] | {"holiday_name": "Again"}]
        ),
        1,
        ("grain",),
        built=True,
    ),
    # Two rows may be off by half of 0.000001 each, so 0.000002 is too much.
    "bridge_weights_are_off": Scenario(
        BRIDGE, shares("0.5", "0.499998"), 1, ("account_id",), check="weights", built=True
    ),
    "bridge_weight_is_negative": Scenario(
        BRIDGE, shares("1.5", "-0.5"), 1, ("negative",), check="weights", built=True
    ),
}


# --- runs ---------------------------------------------------------------------------------------

type Content = dict[str, list[tuple[Any, ...]]]


def content(project: Project) -> Content:
    """Every table and view that is no source, with its rows. Finds what a binding keeps aside."""
    ours = {source_table(name) for name in SOURCES}
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        names = connection.execute(
            "select table_schema || '.' || table_name from information_schema.tables"
        ).fetchall()
        return {
            name: sorted(connection.execute(f"from {name}").fetchall(), key=repr)
            for (name,) in names
            if name not in ours
        }


@dataclass(frozen=True, slots=True)
class Outcome:
    done: Done
    before: Content
    after: Content
    exists: bool


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Project]]:
    """One project per binding with the first load built. Copies are made next to them."""
    folder = tmp_path_factory.mktemp("pattern-negative")
    pristine = pattern_project(folder / "pristine")
    for source, rows in LOAD.sources.items():
        write_source(pristine, source, rows)

    def load(binding: str) -> Project:
        project = pristine.copy(folder / binding)
        build(project, *STATEFUL, binding=binding, run_at=LOAD.run_at).ok()
        return project

    found = parallel({b: (lambda b=b: load(b)) for b in BINDINGS if INSTALLED[b]})
    yield {b: found[b] for b in BINDINGS if INSTALLED[b]}
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="module")
def outcomes(loaded: dict[str, Project]) -> Results[tuple[str, str], Outcome]:
    def run(binding: str, name: str) -> Outcome:
        scenario = SCENARIOS[name]
        project = loaded[binding].copy(loaded[binding].root.with_name(f"{binding}-{name}"))
        scenario.change(project)
        before = content(project)
        where = relation(project, scenario.transform, binding)
        done = build(project, scenario.transform, binding=binding, run_at=CHANGE.run_at)
        outcome = Outcome(done, before, content(project), read(project, where) is not None)
        shutil.rmtree(project.root, ignore_errors=True)
        shutil.rmtree(project.home, ignore_errors=True)
        return outcome

    jobs = {(b, n): (lambda b=b, n=n: run(b, n)) for b in loaded for n in SCENARIOS}
    return parallel(jobs, workers=8)


@pytest.mark.parametrize("name", SCENARIOS)
@pytest.mark.parametrize("binding", PARAMS)
def test_the_run_is_refused(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    scenario, outcome = SCENARIOS[name], outcomes[binding, name]
    failed(outcome.done, scenario.code, *scenario.words)
    if scenario.check is not None:
        (item,) = outcome.done.data["transforms"]
        wrong = [check["check"] for check in item["checks"] if not check["passed"]]
        assert wrong == [scenario.check]


@pytest.mark.parametrize("name", [name for name, s in SCENARIOS.items() if not s.built])
@pytest.mark.parametrize("binding", PARAMS)
def test_a_refused_run_writes_nothing(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    outcome = outcomes[binding, name]
    assert set(outcome.after) == set(outcome.before)
    for table, rows in outcome.before.items():
        assert outcome.after[table] == rows, table


@pytest.mark.parametrize("text", ["yesterday", "2026-13-01T00:00:00Z", "2026-02-30", "", "1770000"])
def test_a_run_time_that_is_no_time_is_a_usage_error(loaded: dict[str, Project], text: str) -> None:
    project = next(iter(loaded.values()))
    failed(project.json("transform", "build", SCD2, "--run-at", text), 2)


@pytest.mark.parametrize("binding", PARAMS)
def test_a_full_refresh_accepts_the_new_columns(loaded: dict[str, Project], binding: str) -> None:
    """The way out that the refusal names: the relation starts from empty with the new column."""
    project = loaded[binding].copy(loaded[binding].root.with_name(f"{binding}-refreshed"))
    chosen = (SCD1, SCD2, SCD2_PAIR)
    for name in chosen:
        another_column(name)(project)
    done = build(project, *chosen, binding=binding, full_refresh=True, run_at=CHANGE.run_at)
    items = {item["id"]: item for item in done.ok()["transforms"]}
    assert {name for name in chosen if items[name]["warnings"]} == set(chosen) & set(HISTORIES)
    for name in chosen:
        found = read(project, relation(project, name, binding))
        assert found is not None
        assert found.names[1] == "source_name"
        assert {row["source_name"] for row in found.rows} == {"crm"}
