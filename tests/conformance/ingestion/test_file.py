"""Conformance of file ingestion (SPEC 12, 30) with the daily ad spend drops of MKT-001.

Solved when: the suite is green for every source type with both bindings, including the incremental
run after `harness demo mutate`.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from estate_project import Project, Results, create, parallel
from ingestion_support import (
    COLUMNS,
    SPEND,
    Load,
    drops,
    error_text,
    full_bindings,
    ingest,
    own_columns,
    set_load,
    set_source,
    sha256,
    spend_rows,
    unchanged,
)

from estate.sources import DROPS

BINDINGS = full_bindings("file")
NEW_DAY = "adspend_2026-07-03.csv"  # what the first `harness demo mutate` drops
HEADER = "spend_date,campaign_code,spend_usd,impressions,clicks\n"
GOOD = "2026-07-10,CP003,10.50,100,5\n"
FIRST, SECOND = "adspend_2026-07-10.csv", "adspend_2026-07-11.csv"

type Story = dict[str, Load]
type Outcome = tuple[Project, Story]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("file") / "pristine")


@pytest.fixture(scope="module")
def loaded(pristine: Project) -> Results[str, tuple[Project, Load]]:
    """One project per binding after the first load."""

    def load(binding: str) -> tuple[Project, Load]:
        project = pristine.copy(pristine.root.with_name(f"loaded-{binding}"))
        return project, ingest(project, SPEND, binding)

    return parallel({b: (lambda b=b: load(b)) for b in BINDINGS})


def drop(project: Project, name: str, text: str) -> Path:
    path = project.root / DROPS / name
    path.write_text(text, encoding="utf-8")
    return path


def incremental(project: Project, binding: str) -> Story:
    story = {"rerun": ingest(project, SPEND, binding)}
    project.mutate()
    story["mutated"] = ingest(project, SPEND, binding)
    story["again"] = ingest(project, SPEND, binding)
    return story


def corrected(project: Project, binding: str) -> Story:
    """The ad platform sends a day again under the same name: one value less, one row less."""
    path = project.root / DROPS / "adspend_2026-06-30.csv"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    lines[1] = "2026-06-30,CP003,90.01,8855,253\n"
    path.write_text("".join(lines[:-1]), encoding="utf-8")
    return {"corrected": ingest(project, SPEND, binding)}


def renamed(project: Project, binding: str) -> Story:
    """The same content under a second name, when the content is the identity."""
    folder = project.root / DROPS
    shutil.copy(folder / "adspend_2026-06-30.csv", folder / "adspend_copy.csv")
    return {"renamed": ingest(project, SPEND, binding)}


def foreign(project: Project, binding: str) -> Story:
    """Files that do not match the pattern are not part of the source."""
    drop(project, "readme.csv", "this,is\nno,spend\n")
    drop(project, "adspend_2026-07-12.csv.part", HEADER + GOOD)
    return {"foreign": ingest(project, SPEND, binding)}


def replace(project: Project, binding: str) -> Story:
    """A full load forgets the rows of a file that is gone."""
    set_load(project, SPEND, mode="full", strategy="replace")
    (project.root / DROPS / "adspend_2026-01-01.csv").unlink()
    return {"replaced": ingest(project, SPEND, binding)}


def bad_second_file(line: str) -> Callable[[Project, str], Story]:
    """Two new files. Line 3 of the second one is wrong, so the first one must not stay."""

    def scenario(project: Project, binding: str) -> Story:
        drop(project, FIRST, HEADER + GOOD)
        text = HEADER + "2026-07-11,CP003,10.50,100,5\n"
        drop(project, SECOND, text + line)
        story = {"broken": ingest(project, SPEND, binding)}
        drop(project, SECOND, text + "2026-07-11,CP004,7.25,90,4\n")
        story["fixed"] = ingest(project, SPEND, binding)
        return story

    return scenario


BAD_LINES = {
    "text for a number": "2026-07-11,CP004,ten,90,4\n",
    "fraction for an integer": "2026-07-11,CP004,7.25,90.5,4\n",
    "more cents than the type holds": "2026-07-11,CP004,7.255,90,4\n",
    "impossible date": "2026-02-30,CP004,7.25,90,4\n",
    "missing field": "2026-07-11,CP004,7.25,90\n",
    "field too many": "2026-07-11,CP004,7.25,90,4,9\n",
}
BAD_KEYS = {
    "key twice": "2026-07-11,CP003,7.25,90,4\n",
    "empty key": "2026-07-11,,7.25,90,4\n",
}
SCENARIOS: dict[str, Callable[[Project, str], Story]] = {
    "incremental": incremental,
    "corrected": corrected,
    "foreign": foreign,
    "replace": replace,
    **{name: bad_second_file(line) for name, line in (BAD_LINES | BAD_KEYS).items()},
}


@pytest.fixture(scope="module")
def outcomes(
    loaded: Results[str, tuple[Project, Load]], pristine: Project
) -> Results[tuple[str, str], Outcome]:
    def run(name: str, binding: str) -> Outcome:
        base, _ = loaded[binding]
        project = base.copy(pristine.root.with_name(f"{name.replace(' ', '-')}-{binding}"))
        return project, SCENARIOS[name](project, binding)

    return parallel({(n, b): (lambda n=n, b=b: run(n, b)) for n in SCENARIOS for b in BINDINGS})


each_binding = pytest.mark.parametrize("binding", BINDINGS)


# --- full load ------------------------------------------------------------------------------------


@each_binding
def test_full_load_equals_the_files(
    loaded: Results[str, tuple[Project, Load]], pristine: Project, binding: str
) -> None:
    _, load = loaded[binding]
    assert load.rows == len(load.table.rows) == 1325
    assert load.table.only(COLUMNS[SPEND]) == spend_rows(pristine)
    assert load.done.data["files"] == sorted(drops(pristine))


@each_binding
def test_landing_matches_the_contract(
    loaded: Results[str, tuple[Project, Load]], binding: str
) -> None:
    columns = loaded[binding][1].table.columns
    assert {name: columns.get(name) for name in COLUMNS[SPEND]} == COLUMNS[SPEND]
    assert columns.keys() - COLUMNS[SPEND].keys() <= own_columns(binding)


@each_binding
def test_every_row_names_its_file_and_the_checksum(
    loaded: Results[str, tuple[Project, Load]], pristine: Project, binding: str
) -> None:
    rows = loaded[binding][1].table.rows
    shown = {(row["_source_file"], row["_source_checksum"]) for row in rows}
    assert shown == {(name, sha256(path)) for name, path in drops(pristine).items()}
    assert all(row["spend_date"].isoformat() in row["_source_file"] for row in rows)


def test_bindings_land_the_same_table(loaded: Results[str, tuple[Project, Load]]) -> None:
    names = [*COLUMNS[SPEND], "_source_file", "_source_checksum"]
    tables = [loaded[binding][1].table.only(names) for binding in BINDINGS]
    assert tables[0]
    assert all(table == tables[0] for table in tables)


# --- incremental ----------------------------------------------------------------------------------


@each_binding
@pytest.mark.parametrize("step", ["rerun", "again"])
def test_rerun_loads_nothing(
    outcomes: Results[tuple[str, str], Outcome], binding: str, step: str
) -> None:
    load = outcomes["incremental", binding][1][step]
    assert (load.rows, load.done.data["files"]) == (0, [])


@each_binding
def test_incremental_after_mutate_loads_exactly_one_file(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    project, story = outcomes["incremental", binding]
    assert story["mutated"].done.ok()["files"] == [NEW_DAY]
    assert story["mutated"].rows == 3
    assert story["mutated"].table.only(COLUMNS[SPEND]) == spend_rows(project)


@each_binding
def test_a_corrected_file_replaces_its_old_rows(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    project, story = outcomes["corrected", binding]
    assert story["corrected"].done.ok()["files"] == ["adspend_2026-06-30.csv"]
    shown = story["corrected"].table.only(COLUMNS[SPEND])
    assert shown == spend_rows(project)
    assert Decimal("90.01") in {row["spend_usd"] for row in shown}


@each_binding
def test_only_files_of_the_pattern_are_loaded(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    load = outcomes["foreign", binding][1]["foreign"]
    assert (load.rows, load.done.data["files"]) == (0, [])


@each_binding
def test_replace_forgets_a_file_that_is_gone(
    outcomes: Results[tuple[str, str], Outcome], binding: str
) -> None:
    project, story = outcomes["replace", binding]
    assert story["replaced"].table.only(COLUMNS[SPEND]) == spend_rows(project)
    assert len(drops(project)) == 180


@each_binding
def test_a_file_known_by_its_checksum_is_not_loaded_twice(pristine: Project, binding: str) -> None:
    project = pristine.copy(pristine.root.with_name(f"checksum-{binding}"))
    set_source(project, SPEND, file_key=["checksum"])
    before = ingest(project, SPEND, binding)
    assert before.rows == 1325
    load = renamed(project, binding)["renamed"]
    assert load.rows == 0
    unchanged(before, load)


# --- failures -------------------------------------------------------------------------------------


@each_binding
@pytest.mark.parametrize("name", [*BAD_LINES, *BAD_KEYS])
def test_a_bad_line_changes_nothing_and_the_next_run_completes(
    loaded: Results[str, tuple[Project, Load]],
    outcomes: Results[tuple[str, str], Outcome],
    binding: str,
    name: str,
) -> None:
    project, story = outcomes[name, binding]
    error_text(story["broken"])
    unchanged(loaded[binding][1], story["broken"])
    assert story["fixed"].done.ok()["files"] == [FIRST, SECOND]
    assert story["fixed"].rows == 3
    assert story["fixed"].table.only(COLUMNS[SPEND]) == spend_rows(project)


@each_binding
@pytest.mark.parametrize("name", list(BAD_LINES))
def test_a_bad_line_is_named(
    outcomes: Results[tuple[str, str], Outcome], binding: str, name: str
) -> None:
    load = outcomes[name, binding][1]["broken"]
    error_text(load, SECOND)
    where = load.done.text.replace(SECOND, " ")
    assert any(f"{mark}3" in where for mark in (":", "line ")), where


@each_binding
def test_a_missing_folder_is_no_empty_source(
    loaded: Results[str, tuple[Project, Load]], pristine: Project, binding: str
) -> None:
    project = loaded[binding][0].copy(pristine.root.with_name(f"no-folder-{binding}"))
    shutil.rmtree(project.root / DROPS)
    load = ingest(project, SPEND, binding)
    error_text(load, code=(2, 3))
    unchanged(loaded[binding][1], load)
