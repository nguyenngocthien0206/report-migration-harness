"""The relation of the contract is the only record of a history (SPEC 32, Q-097).

The preferred binding of a project writes to `dev_*`, whichever it is, so a project that changes its
preference goes on with relations that another binding wrote. And a run may stop between two steps
of a tool. Neither may lose, repeat or bend a version.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

import duckdb
import pytest
from estate_project import Project, Results, parallel
from pattern_fixtures import HISTORIES, SCD2, STATEFUL, pattern_project, write_source
from pattern_model import RUNS, in_order, replay
from pattern_story import STORY, Rows, Step
from transform_support import (
    TARGET,
    Snapshot,
    build,
    failed,
    first_choice,
    full_bindings,
    relation,
    row_hash,
    snapshot,
)

from harness.core.registry import discover_bindings, is_installed

INSTALLED = [i.name for i in discover_bindings("transform") if is_installed(i)]
BINDINGS = [name for name in full_bindings() if name in INSTALLED]
STEPS = [step for step in STORY if not step.full_refresh]
LOAD, CHANGE, LATER = STEPS[:3]


def load_sources(project: Project, step: Step) -> None:
    for source, rows in step.sources.items():
        write_source(project, source, rows)


def prefer(project: Project, binding: str) -> None:
    """Make a binding the first choice of the project."""

    def change(config: Any) -> None:
        names = config["bindings"]["transform"]["default"]
        names.remove(binding)
        names.insert(0, binding)

    project.edit("harness.yaml", change)


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    folder = tmp_path_factory.mktemp("pattern-state")
    yield pattern_project(folder / "pristine")
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="module")
def expected() -> dict[str, dict[str, Rows]]:
    return {name: replay(RUNS[name]) for name in STATEFUL}


def problems(found: Snapshot, expected: dict[str, dict[str, Rows]], step: Step) -> list[str]:
    """The transforms whose relation is not what the model gives after a step."""
    wrong = []
    for name in found:
        table = found[name]
        assert table is not None, f"{name} does not exist after {step.name}"
        wanted = sorted(row_hash(row) for row in in_order(expected[name][step.name], table.names))
        if table.hashes() != wanted:
            wrong.append(name)
    return wrong


# --- the preferred binding changes ----------------------------------------------------------------


@pytest.fixture(scope="module")
def switched(pristine: Project) -> Results[str, dict[str, Snapshot]]:
    """The story, with another preferred binding in every run. Keyed by the first one."""

    def run(first: str) -> dict[str, Snapshot]:
        project = pristine.copy(pristine.root.with_name(f"switch-{first}"))
        order = BINDINGS[BINDINGS.index(first) :] + BINDINGS[: BINDINGS.index(first)]
        after = {}
        for number, step in enumerate(STEPS):
            binding = order[number % len(order)]
            prefer(project, binding)
            load_sources(project, step)
            data = build(project, *STATEFUL, run_at=step.run_at).ok()
            assert data["binding"] == binding
            after[step.name] = snapshot(project, first_choice(), STATEFUL)
        return after

    return parallel({name: (lambda name=name: run(name)) for name in BINDINGS})


@pytest.mark.skipif(len(BINDINGS) < 2, reason="needs two installed bindings")
@pytest.mark.parametrize("step", STEPS, ids=[step.name for step in STEPS])
@pytest.mark.parametrize("first", BINDINGS)
def test_another_preferred_binding_goes_on_with_what_is_there(
    switched: Results[str, dict[str, Snapshot]],
    expected: dict[str, dict[str, Rows]],
    first: str,
    step: Step,
) -> None:
    assert problems(switched[first][step.name], expected, step) == []


# --- a run stops halfway --------------------------------------------------------------------------


def undo(project: Project, saved: dict[str, Any], binding: str) -> None:
    """Put the relations of the contracts back, and leave what a tool keeps next to them."""
    with duckdb.connect(str(project.root / TARGET)) as connection:
        for name, table in saved.items():
            connection.register("saved", table)
            where = relation(project, name, binding)
            connection.execute(f"create or replace table {where} as select * from saved")  # noqa: S608
            connection.unregister("saved")


@pytest.mark.parametrize("binding", BINDINGS)
def test_a_run_after_one_that_stopped_halfway_gives_the_right_history(
    pristine: Project, expected: dict[str, dict[str, Rows]], binding: str
) -> None:
    project = pristine.copy(pristine.root.with_name(f"halfway-{binding}"))
    load_sources(project, LOAD)
    build(project, *HISTORIES, binding=binding, run_at=LOAD.run_at).ok()
    with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
        saved = {
            name: connection.execute(f"from {relation(project, name, binding)}").to_arrow_table()
            for name in HISTORIES
        }
    # This run got as far as its own tables, with a source that was corrected afterwards.
    load_sources(project, LATER)
    build(project, *HISTORIES, binding=binding, run_at=CHANGE.run_at).ok()
    undo(project, saved, binding)
    for step in (CHANGE, LATER):
        load_sources(project, step)
        build(project, *HISTORIES, binding=binding, run_at=step.run_at).ok()
        assert problems(snapshot(project, binding, HISTORIES), expected, step) == [], step.name


@pytest.mark.skipif("dbt" not in INSTALLED, reason="dbt is not installed")
def test_dbt_does_not_drop_the_last_copy_of_a_history(pristine: Project) -> None:
    """The relation is gone, by hand or in a first run that stopped: a person has to decide."""
    project = pristine.copy(pristine.root.with_name("gone"))
    load_sources(project, LOAD)
    build(project, SCD2, binding="dbt", run_at=LOAD.run_at).ok()
    where = relation(project, SCD2, "dbt")
    kept = f"{where}__history"

    def versions() -> list[tuple[Any, ...]]:
        with duckdb.connect(str(project.root / TARGET), read_only=True) as connection:
            return sorted(connection.execute(f"from {kept}").fetchall(), key=repr)

    before = versions()
    with duckdb.connect(str(project.root / TARGET)) as connection:
        connection.execute(f"drop table {where}")
    failed(build(project, SCD2, binding="dbt", run_at=CHANGE.run_at), 1, "--full-refresh")
    assert versions() == before
    build(project, SCD2, binding="dbt", run_at=CHANGE.run_at, full_refresh=True).ok()
