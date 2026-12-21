"""Incremental strategies touch exactly their window (SPEC 5.6, 32 rule 3).

Rows of the built relations are marked behind the back of the harness. After a source change, an
incremental run must replace the marked rows inside its window and keep the ones outside it, which a
full rebuild disguised as an incremental run, or a wrong window, cannot do. `--full-refresh` then
removes every mark.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from dataclasses import dataclass

import duckdb
import pytest
from estate_project import Done, Project, Results, parallel
from transform_fixtures import (
    APPEND,
    MERGE,
    OVERWRITE,
)
from transform_support import (
    SALES,
    TARGET,
    Relation,
    build,
    full_bindings,
    must_read,
    relation,
    workspace,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
UNTOUCHED_ORDER = 100  # `harness demo mutate` changes orders 1 to 8 only
LAST_DAY = dt.date(2026, 6, 30)  # the last order day of the estate


@dataclass(frozen=True, slots=True)
class Story:
    """Marked relations after an incremental run and after a full refresh."""

    incremental: Done
    after: dict[str, Relation]
    refreshed: Done
    refreshed_rows: dict[str, Relation]


def mark(project: Project, binding: str) -> None:
    """Change rows inside and outside each window. Cursor and key columns stay as they are."""
    merge, append, days = (relation(project, n, binding) for n in (MERGE, APPEND, OVERWRITE))
    last_days = ", ".join(f"date '{LAST_DAY - dt.timedelta(days=n)}'" for n in (2, 1, 0))
    marks = [
        # merge, cursor modified_at, lookback 1 hour: an old order, and the newest ones.
        (merge, "order_status = 'marked'", f"order_id = {UNTOUCHED_ORDER}"),
        (merge, "order_status = 'marked'", f"modified_at = (select max(modified_at) from {merge})"),  # noqa: S608
        # append, cursor ordered_at, lookback 1 day: an old order, and the newest one.
        (append, "customer_id = -1", f"order_id = {UNTOUCHED_ORDER}"),
        (append, "customer_id = -1", f"ordered_at = (select max(ordered_at) from {append})"),  # noqa: S608
        # insert_overwrite by order_date, lookback 1 day: the day before the window, and in it.
        (days, "order_count = -1", f"order_date in ({last_days})"),
    ]
    with duckdb.connect(str(project.root / TARGET)) as connection:
        for table, assignment, where in marks:
            statement = " ".join(("update", table, "set", assignment, "where", where))
            changed = connection.execute(statement).fetchall()
            assert changed[0][0], f"this marks nothing: {statement}"
        # append: a key of the lookback that went missing must come back (Q-042).
        newest = f"(select max(ordered_at) from {append})"  # noqa: S608
        lookback = f"ordered_at < {newest} and ordered_at >= {newest} - interval '1 day'"
        one = f"(select max(order_id) from {append} where {lookback})"  # noqa: S608
        gone = connection.execute(f"delete from {append} where order_id = {one}").fetchall()  # noqa: S608
        assert gone[0][0] == 1, "no order of the append lookback to take away"


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "transform-window")


@pytest.fixture(scope="module")
def stories(pristine: Project) -> Results[str, Story]:
    def run(binding: str) -> Story:
        names = (MERGE, APPEND, OVERWRITE)
        project = pristine.copy(pristine.root.with_name(f"window-{binding}"))
        build(project, *names, binding=binding).ok()
        mark(project, binding)
        project.mutate()
        project.json("ingest", "run", SALES).ok()
        # The same marked state twice: one copy runs incrementally, the other with --full-refresh.
        refresh = project.copy(project.root.with_name(f"window-refresh-{binding}"))
        second = parallel(
            {
                "incremental": lambda: build(project, *names, binding=binding),
                "refresh": lambda: build(refresh, *names, binding=binding, full_refresh=True),
            },
            workers=2,
        )
        after = {n: must_read(project, relation(project, n, binding)) for n in names}
        again = {n: must_read(refresh, relation(refresh, n, binding)) for n in names}
        return Story(second["incremental"], after, second["refresh"], again)

    return parallel({b: (lambda b=b: run(b)) for b in BINDINGS if INSTALLED[b]})


def rows_where(found: Relation, column: str, value: object) -> list[dict[str, object]]:
    return [row for row in found.rows if row[column] == value]


@pytest.mark.parametrize("binding", PARAMS)
def test_merge_replaces_rows_of_the_window_and_keeps_older_ones(
    stories: Results[str, Story], binding: str
) -> None:
    story = stories[binding]
    story.incremental.ok()
    found = story.after[MERGE]
    old = rows_where(found, "order_id", UNTOUCHED_ORDER)
    assert [row["order_status"] for row in old] == ["marked"], (
        "merge rebuilt rows outside its window"
    )
    newest_before = dt.datetime(2026, 7, 2, 23, 59)  # the highest modified_at of the estate
    in_window = [row for row in found.rows if row["modified_at"] == newest_before]
    assert in_window, "the newest orders of the first load are gone"
    assert all(row["order_status"] != "marked" for row in in_window), "merge kept old rows"
    ids = [row["order_id"] for row in found.rows]
    assert len(ids) == len(set(ids)), "merge inserted keys twice"


@pytest.mark.parametrize("binding", PARAMS)
def test_append_only_adds_rows_after_the_highest_cursor(
    stories: Results[str, Story], binding: str
) -> None:
    story = stories[binding]
    story.incremental.ok()
    found = story.after[APPEND]
    marked = [row for row in found.rows if row["customer_id"] == -1]
    assert UNTOUCHED_ORDER in {row["order_id"] for row in marked}, "append rebuilt old rows"
    assert len(marked) >= 2, "append replaced the row at the highest cursor"
    ids = [row["order_id"] for row in found.rows]
    assert len(ids) == len(set(ids)), "append inserted a row twice"


@pytest.mark.parametrize("binding", PARAMS)
def test_append_takes_back_a_missing_key_of_its_lookback(
    stories: Results[str, Story], binding: str
) -> None:
    story = stories[binding]
    story.incremental.ok()
    found = {row["order_id"] for row in story.after[APPEND].rows}
    wanted = {row["order_id"] for row in story.refreshed_rows[APPEND].rows}
    assert found == wanted, f"append lost {sorted(wanted - found)[:5]}"


@pytest.mark.parametrize("binding", PARAMS)
def test_insert_overwrite_replaces_whole_partitions_of_the_window(
    stories: Results[str, Story], binding: str
) -> None:
    story = stories[binding]
    story.incremental.ok()
    found = story.after[OVERWRITE]
    counts = {
        day: {row["order_count"] for row in rows_where(found, "order_date", day)}
        for day in (LAST_DAY - dt.timedelta(days=n) for n in (2, 1, 0))
    }
    before_window, *window = counts.values()
    assert before_window == {-1}, "insert_overwrite rebuilt a day before its window"
    assert all(-1 not in seen and seen for seen in window), (
        f"the lookback was not rebuilt: {counts}"
    )
    keys = [(row["order_date"], row["region"]) for row in found.rows]
    assert len(keys) == len(set(keys)), "insert_overwrite kept old rows of a partition"


@pytest.mark.parametrize("binding", PARAMS)
def test_full_refresh_rebuilds_incremental_relations_from_scratch(
    stories: Results[str, Story], binding: str
) -> None:
    story = stories[binding]
    assert story.refreshed.ok()["passed"] is True
    merge, append, days = (story.refreshed_rows[n] for n in (MERGE, APPEND, OVERWRITE))
    assert all(row["order_status"] != "marked" for row in merge.rows)
    assert all(row["customer_id"] != -1 for row in append.rows)
    assert all(row["order_count"] != -1 for row in days.rows)
