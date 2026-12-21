"""Transform conformance (SPEC 12): an incremental run after a source change equals a full rebuild.

The source changes through `harness demo mutate` and lands through `harness ingest run`, as in
production. Each incremental build is compared with a build from scratch of the same landing, with a
`--full-refresh` build, and with the rows that the transform's definition asks for.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial

import pytest
from estate_project import Done, Project, Results, parallel
from transform_fixtures import (
    APPEND,
    EVERY_TRANSFORM,
    MART,
    MERGE,
    OVERWRITE,
)
from transform_support import (
    SALES,
    Relation,
    Snapshot,
    build,
    contract_problems,
    expected_rows,
    full_bindings,
    same_rows,
    snapshot,
    workspace,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
USABLE = [b for b in BINDINGS if INSTALLED[b]]
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
INCREMENTAL = (MERGE, APPEND, OVERWRITE)


@dataclass(frozen=True, slots=True)
class Story:
    """A project that was built, changed at the source, loaded and built again."""

    project: Project
    before: Snapshot
    incremental: Done
    after: Snapshot
    refreshed: Done
    refreshed_rows: Snapshot


@dataclass(frozen=True, slots=True)
class Fresh:
    """The same source change, built once from scratch."""

    project: Project
    done: Done
    rows: Snapshot


def change_sources(project: Project) -> None:
    """One more day at the source, loaded into landing."""
    project.mutate()
    project.json("ingest", "run", SALES).ok()


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "transform-incremental")


@pytest.fixture(scope="module")
def runs(pristine: Project) -> Results[tuple[str, str], Story | Fresh]:
    def incremental(binding: str) -> Story:
        project = pristine.copy(pristine.root.with_name(f"incremental-{binding}"))
        build(project, binding=binding).ok()
        before = snapshot(project, binding)
        change_sources(project)
        # The same state twice: one copy runs incrementally, the other with --full-refresh.
        refresh = project.copy(project.root.with_name(f"refresh-{binding}"))
        second = parallel(
            {
                "incremental": lambda: build(project, binding=binding),
                "refresh": lambda: build(refresh, binding=binding, full_refresh=True),
            },
            workers=2,
        )
        return Story(
            project,
            before,
            second["incremental"],
            snapshot(project, binding),
            second["refresh"],
            snapshot(refresh, binding),
        )

    def fresh(binding: str) -> Fresh:
        project = pristine.copy(pristine.root.with_name(f"fresh-{binding}"))
        change_sources(project)
        done = build(project, binding=binding)
        return Fresh(project, done, snapshot(project, binding))

    jobs: dict[tuple[str, str], Callable[[], Story | Fresh]] = {}
    for b in USABLE:
        jobs[b, "incremental"] = partial(incremental, b)
        jobs[b, "fresh"] = partial(fresh, b)
    return parallel(jobs)


def story(runs: Results[tuple[str, str], Story | Fresh], binding: str) -> Story:
    found = runs[binding, "incremental"]
    assert isinstance(found, Story)
    return found


def scratch(runs: Results[tuple[str, str], Story | Fresh], binding: str) -> Fresh:
    found = runs[binding, "fresh"]
    assert isinstance(found, Fresh)
    found.done.ok()
    return found


def present(rows: Snapshot, name: str) -> Relation:
    found = rows[name]
    assert found is not None, f"{name} does not exist"
    return found


@pytest.mark.parametrize("binding", PARAMS)
def test_the_source_change_reaches_every_incremental_relation(
    runs: Results[tuple[str, str], Story | Fresh], binding: str
) -> None:
    """Without this, an incremental run that does nothing would equal the full rebuild."""
    found = story(runs, binding)
    found.incremental.ok()
    for name in (*INCREMENTAL, MART):
        before, after = present(found.before, name), present(found.after, name)
        assert before.hashes() != after.hashes(), f"the change did not reach {name}"


@pytest.mark.parametrize("name", EVERY_TRANSFORM)
@pytest.mark.parametrize("binding", PARAMS)
def test_incremental_after_a_source_change_equals_a_full_rebuild(
    runs: Results[tuple[str, str], Story | Fresh], binding: str, name: str
) -> None:
    found, fresh = story(runs, binding), scratch(runs, binding)
    found.incremental.ok()
    after, rebuilt = present(found.after, name), present(fresh.rows, name)
    assert after.columns == rebuilt.columns
    assert after.hashes() == rebuilt.hashes(), f"{name}: incremental differs from a full rebuild"


@pytest.mark.parametrize("name", EVERY_TRANSFORM)
@pytest.mark.parametrize("binding", PARAMS)
def test_full_refresh_equals_a_build_from_scratch(
    runs: Results[tuple[str, str], Story | Fresh], binding: str, name: str
) -> None:
    found, fresh = story(runs, binding), scratch(runs, binding)
    assert found.refreshed.ok()["passed"] is True
    refreshed, rebuilt = present(found.refreshed_rows, name), present(fresh.rows, name)
    assert refreshed.columns == rebuilt.columns
    assert refreshed.hashes() == rebuilt.hashes()


@pytest.mark.parametrize("name", [n for n in EVERY_TRANSFORM if n != MART])
@pytest.mark.parametrize("binding", PARAMS)
def test_after_the_change_each_relation_holds_what_its_definition_asks_for(
    runs: Results[tuple[str, str], Story | Fresh], binding: str, name: str
) -> None:
    found = story(runs, binding)
    found.incremental.ok()
    after = present(found.after, name)
    expected = expected_rows(found.project, name)
    assert same_rows(after.only(*expected[0]), expected) == []
    assert contract_problems(found.project, name, after) == []


def test_incremental_output_is_identical_across_bindings(
    runs: Results[tuple[str, str], Story | Fresh],
) -> None:
    if len(USABLE) < 2:
        pytest.skip(f"only {USABLE} installed")
    first, *others = [story(runs, b) for b in USABLE]
    for binding, other in zip(USABLE[1:], others, strict=True):
        for name in EVERY_TRANSFORM:
            left, right = present(first.after, name), present(other.after, name)
            assert right.hashes() == left.hashes(), f"{binding} differs on {name}"
