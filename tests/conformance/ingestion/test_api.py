"""Conformance of API ingestion (SPEC 12, 30) with the touchpoints of MKT-002.

Solved when: the suite is green for every source type with both bindings, including the incremental
run after `harness demo mutate`.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from contextlib import ExitStack

import pytest
from estate_project import TOKEN, Project, Results, create, demo_api, parallel
from ingestion_support import (
    COLUMNS,
    TOUCH,
    Load,
    full_bindings,
    ingest,
    own_columns,
    touch_rows,
)
from paged_api import PAGINATION, SIZE, PagedApi, landed, paged_project, records, serving

BINDINGS = full_bindings("api")
STYLES = list(PAGINATION)

type Story = dict[str, Load]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("api") / "pristine")


each_binding = pytest.mark.parametrize("binding", BINDINGS)


# --- the API of the demo --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def stories(pristine: Project) -> Iterator[Results[str, tuple[Project, Story]]]:
    """First load, nothing new, a day of changes, nothing new. Each binding has its own API."""

    def run(project: Project, binding: str) -> tuple[Project, Story]:
        story = {step: ingest(project, TOUCH, binding) for step in ("first", "rerun")}
        project.mutate()
        story |= {step: ingest(project, TOUCH, binding) for step in ("mutated", "again")}
        return project, story

    with ExitStack() as stack:
        jobs = {}
        for binding in BINDINGS:
            project = pristine.copy(pristine.root.with_name(f"story-{binding}"))
            stack.enter_context(demo_api(project))
            jobs[binding] = lambda p=project, b=binding: run(p, b)
        yield parallel(jobs)


@each_binding
def test_full_load_equals_the_api(
    stories: Results[str, tuple[Project, Story]], pristine: Project, binding: str
) -> None:
    """Two pages. The campaign of a direct visit is null, and local times become UTC."""
    _, story = stories[binding]
    assert story["first"].rows == len(story["first"].table.rows) == 851
    shown = story["first"].table.only(COLUMNS[TOUCH])
    assert shown == touch_rows(pristine)
    assert sum(row["campaign_id"] is None for row in shown) == 248
    assert story["first"].done.data["files"] == []


@each_binding
def test_landing_matches_the_contract(
    stories: Results[str, tuple[Project, Story]], binding: str
) -> None:
    columns = stories[binding][1]["first"].table.columns
    assert {name: columns.get(name) for name in COLUMNS[TOUCH]} == COLUMNS[TOUCH]
    assert columns.keys() - COLUMNS[TOUCH].keys() <= own_columns(binding)


@each_binding
@pytest.mark.parametrize("step", ["rerun", "again"])
def test_rerun_loads_nothing(
    stories: Results[str, tuple[Project, Story]], binding: str, step: str
) -> None:
    assert stories[binding][1][step].rows == 0


@each_binding
def test_incremental_after_mutate_loads_exactly_the_new_touchpoints(
    stories: Results[str, tuple[Project, Story]], binding: str
) -> None:
    project, story = stories[binding]
    assert story["mutated"].rows == 10
    rows = story["mutated"].table.only(COLUMNS[TOUCH])
    assert len({row["touchpoint_id"] for row in rows}) == len(rows) == 861
    assert rows == touch_rows(project)


def test_bindings_land_the_same_table(stories: Results[str, tuple[Project, Story]]) -> None:
    tables = [stories[binding][1]["again"].table.only(COLUMNS[TOUCH]) for binding in BINDINGS]
    assert tables[0]
    assert all(table == tables[0] for table in tables)


# --- ways to page ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def paged(pristine: Project) -> Results[tuple[str, str], tuple[PagedApi, Story]]:
    """A full load of 30 records, and one after a record is gone.

    The last page is exactly full, so a client that stops at a short page must ask once more.
    """

    def run(style: str, binding: str) -> tuple[PagedApi, Story]:
        api = PagedApi(style, records(pristine, 3 * SIZE), TOKEN)
        with serving(api):
            project = paged_project(pristine, f"{style}-{binding}", api, incremental=False)
            story = {"all": ingest(project, TOUCH, binding)}
            if style == "page":
                api.rows = api.rows[:4] + api.rows[5:]
                story["one less"] = ingest(project, TOUCH, binding)
        return api, story

    return parallel({(s, b): (lambda s=s, b=b: run(s, b)) for s in STYLES for b in BINDINGS})


@each_binding
@pytest.mark.parametrize("style", STYLES)
def test_every_page_is_loaded_once(
    paged: Results[tuple[str, str], tuple[PagedApi, Story]],
    pristine: Project,
    binding: str,
    style: str,
) -> None:
    api, story = paged[style, binding]
    assert story["all"].rows == 3 * SIZE
    assert story["all"].table.only(COLUMNS[TOUCH]) == landed(records(pristine, 3 * SIZE))
    assert [len(api.pages(page)) >= 1 for page in range(3)] == [True] * 3


@each_binding
def test_replace_forgets_a_record_that_is_gone(
    paged: Results[tuple[str, str], tuple[PagedApi, Story]], binding: str
) -> None:
    api, story = paged["page", binding]
    assert len(api.rows) == 3 * SIZE - 1
    assert story["one less"].table.only(COLUMNS[TOUCH]) == landed(api.rows)


# --- the watermark --------------------------------------------------------------------------------


@each_binding
def test_records_on_the_watermark_are_picked_up(pristine: Project, binding: str) -> None:
    """A new and a changed record with the very time that was loaded last, and one an hour later.

    The API refuses a time without an offset. A time sent with the wrong offset misses records.
    """
    api = PagedApi("cursor", records(pristine, 5), TOKEN)
    last = api.rows[-1]["touched_at"]
    later = (dt.datetime.fromisoformat(last) + dt.timedelta(hours=1)).isoformat()
    with serving(api):
        project = paged_project(pristine, f"watermark-{binding}", api, incremental=True)
        assert ingest(project, TOUCH, binding).rows == 5
        api.rows = [
            *api.rows[:-1],
            api.rows[-1] | {"channel_code": "CHANGED"},
            api.rows[0] | {"touchpoint_id": 900_001, "touched_at": last},
            api.rows[0] | {"touchpoint_id": 900_002, "touched_at": later},
        ]
        load = ingest(project, TOUCH, binding)
    assert load.rows == 3
    assert load.table.only(COLUMNS[TOUCH]) == landed(api.rows)
