"""Every SPEC 32 pattern passes transform conformance with every full binding (criterion 19).

`select`, `fact_transaction` and `fact_periodic_snapshot` are also covered by `test_build.py` and
`test_incremental.py`. Here every other pattern goes through one story of source states: a first
load, changes, deletes, returning keys, a run without any change, and a full refresh. After every
run the relation is compared with a Python model of the pattern (`pattern_model.py`), so a pattern
that is right at the end by luck but wrong on the way fails too.
"""

from __future__ import annotations

import datetime as dt
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from operator import itemgetter

import pytest
from estate_project import Done, Project, Results, parallel
from pattern_fixtures import (
    HISTORIES,
    LATE,
    PATTERN_TRANSFORMS,
    RUN_AT_HISTORIES,
    SCD2,
    SCD2_IGNORE,
    SCD2_PAIR,
    STATEFUL,
    UNKNOWN,
    calendar_files,
    pattern_files,
    pattern_project,
    write_source,
)
from pattern_model import RUNS, in_order, replay
from pattern_story import STORY, Rows, Step
from transform_fixtures import column, write_files
from transform_support import (
    Relation,
    Snapshot,
    build,
    contract_problems,
    failed,
    full_bindings,
    must_read,
    ordered,
    relation,
    row_hash,
    snapshot,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
STEPS = [step.name for step in STORY]
NAMES = {name: name.rsplit(".", 1)[1] for name in PATTERN_TRANSFORMS}
EACH = pytest.mark.parametrize("name", PATTERN_TRANSFORMS, ids=NAMES.values())


@dataclass(frozen=True, slots=True)
class Told:
    """What every run of the story said and left behind."""

    project: Project
    done: dict[str, Done]
    after: dict[str, Snapshot]
    rendered: dict[str, dict[str, bytes]]
    same_time: Done  # another source, but the run time of the latest versions
    after_same_time: Snapshot
    earlier: Done  # a run time before the latest versions
    after_earlier: Snapshot


def load_sources(project: Project, step: Step) -> None:
    for source, rows in step.sources.items():
        write_source(project, source, rows)


def rendered_files(project: Project, binding: str) -> dict[str, bytes]:
    """What the harness wrote for a binding, without what the tool adds when it runs."""
    folder = project.root / "build" / "transform" / binding
    found = {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }
    return {
        name: text
        for name, text in found.items()
        if not {"target", "logs"} & set(name.split("/")) and not name.endswith(".user.yml")
    }


def tell(project: Project, binding: str) -> Told:
    """Run the story with one binding. The two odd runs come right before the full refresh."""
    done, after, rendered = {}, {}, {}
    odd: tuple[Done, Snapshot, Done, Snapshot] | None = None
    steps = {step.name: step for step in STORY}
    for step in STORY:
        if step.full_refresh:
            load_sources(project, steps["load"])
            latest = steps["return"].run_at
            same = build(project, *RUN_AT_HISTORIES, binding=binding, run_at=latest)
            after_same = snapshot(project, binding, PATTERN_TRANSFORMS)
            before = steps["delete"].run_at
            earlier = build(project, *RUN_AT_HISTORIES, binding=binding, run_at=before)
            odd = same, after_same, earlier, snapshot(project, binding, PATTERN_TRANSFORMS)
        load_sources(project, step)
        done[step.name] = build(
            project,
            *PATTERN_TRANSFORMS,
            binding=binding,
            full_refresh=step.full_refresh,
            run_at=step.run_at,
        )
        after[step.name] = snapshot(project, binding, PATTERN_TRANSFORMS)
        rendered[step.name] = rendered_files(project, binding)
    assert odd is not None
    return Told(project, done, after, rendered, *odd)


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    folder = tmp_path_factory.mktemp("transform-patterns")
    yield pattern_project(folder / "pristine")
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture(scope="module")
def told(pristine: Project) -> Results[str, Told]:
    def run(binding: str) -> Told:
        return tell(pristine.copy(pristine.root.with_name(f"story-{binding}")), binding)

    return parallel({b: (lambda b=b: run(b)) for b in BINDINGS if INSTALLED[b]})


@pytest.fixture(scope="module")
def expected() -> dict[str, dict[str, Rows]]:
    """Rows by transform and step, from the Python model."""
    return {name: replay(run) for name, run in RUNS.items()}


def left(told: Told, name: str, step: str) -> Relation:
    found = told.after[step][name]
    assert found is not None, f"{name} does not exist after `{step}`: {told.done[step].text}"
    return found


def compare(found: Relation, wanted: Rows, what: str) -> None:
    """Rows and column order. Shows what is missing and what should not be there."""
    shown = {row_hash(row): row for row in found.rows}
    rows = {row_hash(row): row for row in in_order(wanted, found.names)}
    missing = [row for key, row in rows.items() if key not in shown]
    extra = [row for key, row in shown.items() if key not in rows]
    assert (ordered(missing)[:4], ordered(extra)[:4]) == ([], []), what
    assert len(found.rows) == len(wanted), f"{what}: a row is there twice"


# --- every pattern, every run, every binding ------------------------------------------------------


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("binding", PARAMS)
def test_every_run_passes_its_checks_and_shows_its_run_time_in_utc(
    told: Results[str, Told], binding: str, step: str
) -> None:
    data = told[binding].done[step].ok()
    assert data["passed"] is True
    assert {item["id"] for item in data["transforms"]} == set(PATTERN_TRANSFORMS)
    shown = dt.datetime.fromisoformat(data["run_at"])
    (wanted,) = [s.moment for s in STORY if s.name == step]
    assert shown == wanted.replace(tzinfo=dt.UTC)


@pytest.mark.parametrize("step", STEPS)
@EACH
@pytest.mark.parametrize("binding", PARAMS)
def test_every_spec_32_pattern_passes_transform_conformance(
    told: Results[str, Told],
    expected: dict[str, dict[str, Rows]],
    binding: str,
    name: str,
    step: str,
) -> None:
    compare(left(told[binding], name, step), expected[name][step], f"{NAMES[name]} after {step}")


@EACH
def test_all_bindings_leave_the_same_relation_after_every_run(
    told: Results[str, Told], name: str
) -> None:
    first, *others = [binding for binding in BINDINGS if INSTALLED[binding]]
    for step in STEPS:
        one = left(told[first], name, step)
        for other in others:
            two = left(told[other], name, step)
            assert two.columns == one.columns, f"{first} and {other} after {step}"
            assert two.hashes() == one.hashes(), f"{first} and {other} after {step}"


@EACH
@pytest.mark.parametrize("binding", PARAMS)
def test_every_pattern_has_the_columns_types_and_grain_of_its_contract(
    told: Results[str, Told], binding: str, name: str
) -> None:
    found = told[binding]
    for step in ("load", "repeat"):
        assert contract_problems(found.project, name, left(found, name, step)) == [], step


@EACH
@pytest.mark.parametrize("binding", PARAMS)
def test_a_later_run_with_an_unchanged_source_changes_nothing(
    told: Results[str, Told], binding: str, name: str
) -> None:
    found = told[binding]
    assert left(found, name, "repeat").hashes() == left(found, name, "return").hashes()


@pytest.mark.parametrize("binding", PARAMS)
def test_a_history_has_no_overlaps_and_one_open_version_per_key(
    told: Results[str, Told], binding: str
) -> None:
    """Read from the relation alone, so that a wrong model cannot hide it."""
    for name in HISTORIES:
        start, end = "valid_from", "valid_to"
        if name == SCD2_IGNORE:
            start, end = "effective_from", "effective_to"
        keys = ("part_a", "part_b") if name == SCD2_PAIR else ("item_id",)
        versions: dict[tuple[object, ...], Rows] = {}
        for row in left(told[binding], name, "repeat").rows:
            versions.setdefault(tuple(row[key] for key in keys), []).append(row)
        assert any(len(rows) > 1 for rows in versions.values()), f"{name} kept no history"
        for key, rows in versions.items():
            rows.sort(key=itemgetter(start))
            for old, new in pairwise(rows):
                assert old[end] is not None and old[start] < old[end] <= new[start], (name, key)


# --- run times ------------------------------------------------------------------------------------


@pytest.mark.parametrize("binding", PARAMS)
def test_the_same_run_time_again_changes_nothing_and_warns(
    told: Results[str, Told], binding: str
) -> None:
    """The source had changed, so only the run time can have stopped the run."""
    found = told[binding]
    data = found.same_time.ok()
    for item in data["transforms"]:
        assert item["warnings"], f"{item['id']} says nothing"
    for name in RUN_AT_HISTORIES:
        after = found.after_same_time[name]
        assert after is not None
        assert after.hashes() == left(found, name, "repeat").hashes(), name


@pytest.mark.parametrize("binding", PARAMS)
def test_a_run_time_before_the_history_is_refused(told: Results[str, Told], binding: str) -> None:
    found = told[binding]
    failed(found.earlier, 2, "run")
    for name in STATEFUL:
        after = found.after_earlier[name]
        assert after is not None
        assert after.hashes() == left(found, name, "repeat").hashes(), name


@pytest.mark.parametrize("binding", PARAMS)
def test_a_full_refresh_warns_that_histories_lost_their_versions(
    told: Results[str, Told], binding: str
) -> None:
    data = told[binding].done["refresh"].ok()
    warned = {item["id"] for item in data["transforms"] if item["warnings"]}
    assert warned == set(HISTORIES)


@pytest.mark.parametrize("binding", PARAMS)
def test_a_run_without_a_run_time_uses_the_clock_in_utc(pristine: Project, binding: str) -> None:
    """The history starts now, in UTC, also on a machine in another time zone."""
    project = pristine.copy(pristine.root.with_name(f"clock-{binding}"))
    load_sources(project, STORY[0])
    before = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    done = build(project, SCD2, binding=binding, extra_env={"TZ": "Asia/Ho_Chi_Minh"})
    after = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    shown = dt.datetime.fromisoformat(done.ok()["run_at"]).replace(tzinfo=None)
    assert before <= shown <= after
    starts = {
        row["valid_from"] for row in must_read(project, relation(project, SCD2, binding)).rows
    }
    assert starts == {shown}


@pytest.mark.parametrize("binding", PARAMS)
def test_the_rendered_files_do_not_depend_on_the_run_time(
    told: Results[str, Told], binding: str
) -> None:
    rendered = told[binding].rendered
    assert len(rendered["load"]) > len(PATTERN_TRANSFORMS)
    for step in STORY:
        assert rendered[step.name] == rendered["load"], step.name
        for name, text in rendered[step.name].items():
            assert step.moment.date().isoformat().encode() not in text, name


# --- late data ------------------------------------------------------------------------------------


@pytest.mark.parametrize("binding", PARAMS)
def test_a_late_member_replaces_the_unknown_member_inside_the_lookback(
    told: Results[str, Told], binding: str
) -> None:
    """SPEC 32 rule 3. Event 2 is past the lookback when its member arrives, so it stays."""

    def keys(step: str) -> dict[int, int]:
        return {r["event_id"]: r["member_key"] for r in left(told[binding], LATE, step).rows}

    assert keys("load") == {1: 1001, 2: UNKNOWN, 3: UNKNOWN, 4: UNKNOWN}
    assert keys("change") == {1: 1001, 2: UNKNOWN, 3: 1003, 4: UNKNOWN}
    assert keys("delete")[5] == UNKNOWN
    assert keys("return")[5] == 1005
    assert keys("refresh")[2] == 1002


# --- weeks of a periodic snapshot -----------------------------------------------------------------

WEEK_CALENDAR = "tr.intermediate.sales.week_calendar"
SUNDAY_WEEKS = "tr.intermediate.sales.sunday_weeks"
MONDAY_WEEKS = "tr.intermediate.sales.monday_weeks"
WRONG_WEEKS = "tr.intermediate.sales.wrong_weeks"
# 2026-01-01 is a Thursday, 01-05 a Monday, 01-09 a Friday, 01-12 a Monday. The two extra events are
# on Sundays, the only day that the two kinds of week disagree on.
SUNDAYS = [
    {
        "event_id": 90 + n,
        "member_code": None,
        "event_at": dt.datetime(2026, 1, day, 23),
        "amount": 1,
    }
    for n, day in enumerate((4, 11))
]


def weekly(name: str, sql: str, inputs: dict[str, str]) -> dict[str, str]:
    spec = {
        "pattern": "fact_periodic_snapshot",
        "snapshot_period": "week",
        "grain": ["week_start"],
        "inputs": inputs,
    }
    columns = [column("week_start", "date"), column("event_count", "integer")]
    return pattern_files(name, spec, columns, sql)


def weekly_files() -> dict[str, str]:
    events = {"events": "land.sales.pattern_event"}
    with_calendar = events | {"calendar": WEEK_CALENDAR}
    monday = (
        "select date_trunc('week', e.event_at) as week_start, count(*) as event_count\n"
        "from events as e\n{join}group by date_trunc('week', e.event_at)\n"
    )
    joined = "join calendar as c on c.calendar_date = date_trunc('day', e.event_at)\n"
    fields = {
        "start": "2026-01-01",
        "end": "2026-01-31",
        "fiscal_year_start_month": 1,
        "week_start": "sunday",
    }
    return (
        calendar_files(WEEK_CALENDAR, fields, ("calendar_date", "week_start_date"))
        | weekly(
            SUNDAY_WEEKS,
            "select c.week_start_date as week_start, count(*) as event_count\n"
            f"from events as e\n{joined}group by c.week_start_date\n",
            with_calendar,
        )
        | weekly(MONDAY_WEEKS, monday.format(join=""), events)
        | weekly(WRONG_WEEKS, monday.format(join=joined), with_calendar)
    )


@pytest.fixture(scope="module")
def weeks(pristine: Project) -> Results[tuple[str, str], tuple[Done, Snapshot]]:
    names = {"right": (SUNDAY_WEEKS, MONDAY_WEEKS), "wrong": (WRONG_WEEKS,)}

    def run(binding: str, case: str) -> tuple[Done, Snapshot]:
        project = pristine.copy(pristine.root.with_name(f"weeks-{case}-{binding}"))
        write_files(project, weekly_files())
        write_source(project, "pattern_event", [*STORY[-1].sources["pattern_event"], *SUNDAYS])
        done = build(project, *names[case], binding=binding)
        return done, snapshot(project, binding, names[case])

    jobs = {(b, c): (lambda b=b, c=c: run(b, c)) for b in BINDINGS if INSTALLED[b] for c in names}
    return parallel(jobs)


@pytest.mark.parametrize("binding", PARAMS)
def test_weekly_periods_start_on_the_first_day_of_the_calendar_or_else_on_monday(
    weeks: Results[tuple[str, str], tuple[Done, Snapshot]], binding: str
) -> None:
    done, found = weeks[binding, "right"]
    done.ok()
    moments = [r["event_at"] for r in (*STORY[-1].sources["pattern_event"], *SUNDAYS)]
    for name, days_back in (
        (SUNDAY_WEEKS, lambda day: day.isoweekday() % 7),
        (MONDAY_WEEKS, lambda day: day.weekday()),
    ):
        counts: dict[dt.date, int] = {}
        for moment in moments:
            start = moment.date() - dt.timedelta(days=days_back(moment.date()))
            counts[start] = counts.get(start, 0) + 1
        shown = found[name]
        assert shown is not None
        assert {r["week_start"]: r["event_count"] for r in shown.rows} == counts, name


@pytest.mark.parametrize("binding", PARAMS)
def test_monday_weeks_fail_when_the_calendar_starts_on_sunday(
    weeks: Results[tuple[str, str], tuple[Done, Snapshot]], binding: str
) -> None:
    done, _ = weeks[binding, "wrong"]
    failed(done, 1, "first day")
    wrong = next(item for item in done.data["transforms"] if item["id"] == WRONG_WEEKS)
    assert [check["check"] for check in wrong["checks"] if not check["passed"]] == ["period"]
