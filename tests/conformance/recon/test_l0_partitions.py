"""L0 per partition: what the source has, landing has, day by day and file by file (SPEC 25.1).

Solved when: "An L0 recon passes after ingestion; `harness demo mutate --gap` produces a break with
partition detail". Both full bindings of databases run every case, each as the preferred one of its
project, because only the preferred binding lands in `dev` and writes breaks.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from estate_project import Done, Project, Results, create, demo_api, parallel
from recon_support import (
    L0_SALES,
    L0_SPEND,
    L0_TOUCH,
    LANDING,
    SALES,
    SPEND,
    STORE,
    TOUCH,
    breaks,
    broken,
    copy_of,
    execute,
    failing,
    full_bindings,
    ids,
    key_of,
    no_breaks,
    one_recon,
    orders,
    ran,
    recon,
    recon_project,
    relation,
    store_records,
    touch_rows,
)

BINDINGS = full_bindings("database")
GAP_DAY = "2026-06-10"
GAP = {(key_of({"order_date": GAP_DAY}), measure) for measure in ("row_count", "amount_vnd")}
# Order 20 is far below the watermark, so no incremental run reads it again.
CHANGED = next(row for row in orders() if row["id"] == 20)
CHANGED_DAY = key_of({"order_date": CHANGED["day"]})


def prefer(project: Project, binding: str) -> None:
    """Make a binding the preferred one for databases."""

    def change(config: Any) -> None:
        layer = config["bindings"]["ingestion"]["database"]
        layer["default"] = [binding, *(name for name in BINDINGS if name != binding)]

    project.edit("harness.yaml", change)


def ingest(project: Project, *args: str) -> Done:
    return project.json("ingest", "run", SALES, *args)


@dataclass(frozen=True, slots=True)
class Clean:
    """A clean load, and the recon after it."""

    project: Project
    load: Done
    run: Done


@pytest.fixture(scope="module")
def clean(tmp_path_factory: pytest.TempPathFactory) -> Results[str, Clean]:
    pristine = recon_project(tmp_path_factory.mktemp("recon-l0") / "pristine")

    def run(binding: str) -> Clean:
        project = copy_of(pristine, f"clean-{binding}")
        prefer(project, binding)
        load = ingest(project)
        return Clean(project, load, recon(project, "--level", "L0"))

    return parallel({name: (lambda name=name: run(name)) for name in BINDINGS})


type Story = tuple[Project, list[Done]]
type Case = Callable[[Project, str], list[Done]]


def l0(project: Project) -> Done:
    return recon(project, "--id", L0_SALES)


def gap_then_load(project: Project, binding: str) -> list[Done]:
    """The gap, the load that misses it, a recon, then everything loaded again."""
    project.mutate("--gap")
    done = [ingest(project), l0(project)]
    execute(project, f"drop table {LANDING}")
    return [*done, ingest(project), l0(project)]


def gap_without_load(project: Project, binding: str) -> list[Done]:
    project.mutate("--gap")
    return [l0(project)]


def next_day(project: Project, binding: str) -> list[Done]:
    """New, changed and deleted orders that no load has brought yet, then the load."""
    project.mutate()
    return [l0(project), ingest(project), l0(project)]


def next_day_and_gap(project: Project, binding: str) -> list[Done]:
    project.mutate()
    project.mutate("--gap")
    return [l0(project)]


def tamper(*statements: str) -> Case:
    def change(project: Project, binding: str) -> list[Done]:
        execute(project, *(text.format(t=LANDING) for text in statements))
        return [l0(project)]

    return change


def silent_change(project: Project, binding: str) -> list[Done]:
    """The source changes an order and leaves its cursor as it was."""
    project.sql("update dbo.SalesOrder set AmountVND = AmountVND + 1 where OrderID = 20")
    return [l0(project)]


def other_binding(project: Project, binding: str) -> list[Done]:
    """The other tool runs into the same gap, in the sandbox of its comparison."""
    (other,) = [name for name in BINDINGS if name != binding]
    first = ingest(project, "--binding", other)
    project.mutate("--gap")
    return [first, ingest(project, "--binding", other)]


CASES: dict[str, Case] = {
    "gap": gap_then_load,
    "gap without load": gap_without_load,
    "next day": next_day,
    "next day and gap": next_day_and_gap,
    "status changed": tamper("update {t} set status = 'P' where order_id = 20"),
    "amount changed": tamper("update {t} set amount_vnd = amount_vnd + 1 where order_id = 20"),
    "delete flag changed": tamper("update {t} set is_deleted = not is_deleted where order_id = 20"),
    "row gone": tamper("delete from {t} where order_id = 20"),
    "row too many": tamper(
        "insert into {t} select * replace (999999999 as order_id) from {t} where order_id = 20"
    ),
    "source changed silently": silent_change,
    "other binding": other_binding,
}


@pytest.fixture(scope="module")
def stories(clean: Results[str, Clean]) -> Results[tuple[str, str], Story]:
    """Every case on its own copy of the clean load."""

    def run(name: str, binding: str) -> Story:
        base = clean[binding]
        base.load.ok()
        project = copy_of(base.project, f"{name.replace(' ', '-')}-{binding}")
        return project, CASES[name](project, binding)

    pairs = [(name, binding) for name in CASES for binding in BINDINGS]
    return parallel({pair: (lambda pair=pair: run(*pair)) for pair in pairs})


both_bindings = pytest.mark.parametrize("binding", BINDINGS)
type Stories = Results[tuple[str, str], Story]


# --- a clean load -------------------------------------------------------------------------------


@both_bindings
def test_l0_passes_after_ingestion(clean: Results[str, Clean], binding: str) -> None:
    found = clean[binding]
    assert found.load.ok()["binding"] == binding, "the project does not prefer this binding"
    data = ran(found.run, 0)
    assert ids(data) == [L0_SALES]
    sales = one_recon(data, L0_SALES)
    assert (sales["level"], sales["passed"], sales["lines"]) == ("L0", True, [])
    # One count and one total per day at least, or the partitions were never looked at.
    assert sales["compared"] >= 2 * len({row["day"] for row in orders()})
    assert sorted(item["id"] for item in data["skipped"]) == [L0_SPEND, L0_TOUCH]
    assert all(item["reason"] for item in data["skipped"])


@both_bindings
def test_a_clean_load_writes_no_break(clean: Results[str, Clean], binding: str) -> None:
    found = clean[binding]
    reconciliation = found.load.ok()["reconciliation"]
    assert reconciliation["checks"], "the totals of the whole table are still there"
    assert reconciliation["partitions"] == []
    assert no_breaks(reconciliation)
    assert no_breaks(ran(found.run, 0))
    assert store_records(found.project) == []


# --- the gap ------------------------------------------------------------------------------------


def assert_gap(lines: dict[tuple[str, str], Any], project: Project) -> None:
    """Five orders of one day are missing, and nothing else is reported."""
    assert set(lines) == GAP
    day = [row for row in orders() if row["day"] == GAP_DAY]
    count = lines[key_of({"order_date": GAP_DAY}), "row_count"]
    assert (count["left"], count["right"]) == (str(len(day) + 5), str(len(day)))
    assert (count["diff"], count["unexplained"]) == ("-5", "-5")
    ((missing,),) = project.sql(
        "select sum(AmountVND) from dbo.SalesOrder where OrderID >= 900000000"
    )
    amount = lines[key_of({"order_date": GAP_DAY}), "amount_vnd"]
    assert Decimal(amount["diff"]) == -missing
    assert Decimal(amount["right"]) == sum(Decimal(int(row["gross"])) for row in day)
    assert {line["root_cause"] for line in lines.values()} == {"ingestion_gap"}


@both_bindings
def test_a_gap_is_found_in_its_partition_by_the_load(stories: Stories, binding: str) -> None:
    project, (load, *_) = stories["gap", binding]
    assert load.code == 1, load.text
    assert load.data["status"] == "failed"
    found = load.data["reconciliation"]
    lines = {(key_of(line["partition"]), line["measure"]): line for line in found["partitions"]}
    assert len(lines) == len(found["partitions"])
    assert_gap(lines, project)
    assert len(found["breaks"]["opened"]) == 2


@both_bindings
def test_a_gap_is_found_by_recon_run_without_a_load(stories: Stories, binding: str) -> None:
    project, (done,) = stories["gap without load", binding]
    data = ran(done, 1)
    assert_gap(failing(data, L0_SALES), project)
    assert sorted(data["breaks"]["opened"]) == sorted(breaks(project))


@both_bindings
def test_a_gap_makes_breaks_with_partition_detail(stories: Stories, binding: str) -> None:
    project, (_, second, *_) = stories["gap", binding]
    data = ran(second, 1)
    first = [r for r in store_records(project) if r["occurrences"] == 1 and r["status"] == "open"]
    assert {(key_of(r["partition"]), r["measure"]) for r in first} == GAP
    for record in first:
        assert record["recon_id"] == L0_SALES
        assert record["env"] == "dev"
        assert record["root_cause"] == "ingestion_gap"
        assert record["accepted_by"] == []
    # The second look finds the same breaks again, not new ones.
    assert data["breaks"]["opened"] == []
    assert sorted(data["breaks"]["seen"]) == sorted(r["id"] for r in first)


@both_bindings
def test_loading_everything_again_resolves_the_breaks(stories: Stories, binding: str) -> None:
    project, (_, _, reload, last) = stories["gap", binding]
    data = reload.ok()
    assert data["rows"]["loaded"] == len(orders()) + 5
    assert data["reconciliation"]["partitions"] == []
    assert sorted(data["reconciliation"]["breaks"]["resolved"]) == sorted(breaks(project))
    assert {key: record["status"] for key, record in broken(project).items()} == dict.fromkeys(
        GAP, "resolved"
    )
    assert no_breaks(ran(last, 0))


# --- rows that wait for the next load -----------------------------------------------------------


@both_bindings
def test_rows_that_wait_for_the_next_load_are_no_break(stories: Stories, binding: str) -> None:
    """Twenty new orders, five changed and three deleted ones: landing is late, not wrong."""
    project, (waiting, load, after) = stories["next day", binding]
    assert ran(waiting, 0)["breaks"]["opened"] == []
    assert load.ok()["rows"]["loaded"] == 28
    assert load.data["reconciliation"]["partitions"] == []
    ran(after, 0)
    assert store_records(project) == []


@both_bindings
def test_a_gap_is_still_found_while_other_rows_wait(stories: Stories, binding: str) -> None:
    _, (done,) = stories["next day and gap", binding]
    assert set(failing(ran(done, 1), L0_SALES)) == GAP


# --- landing or source changed ------------------------------------------------------------------


@both_bindings
@pytest.mark.parametrize(
    ("name", "measures"),
    [
        ("status changed", {"checksum.status"}),
        ("amount changed", {"amount_vnd", "checksum.amount_vnd"}),
        ("source changed silently", {"amount_vnd", "checksum.amount_vnd"}),
    ],
)
def test_a_changed_value_shows_in_its_day_and_column(
    stories: Stories, binding: str, name: str, measures: set[str]
) -> None:
    project, (done,) = stories[name, binding]
    lines = failing(ran(done, 1), L0_SALES)
    assert set(lines) == {(CHANGED_DAY, measure) for measure in measures}
    assert set(broken(project)) == set(lines)
    # Every row is there, so this is no gap. The harness does not guess another cause.
    assert {line["root_cause"] for line in lines.values()} == {None}


@both_bindings
def test_a_changed_delete_flag_shows(stories: Stories, binding: str) -> None:
    _, (done,) = stories["delete flag changed", binding]
    lines = failing(ran(done, 1), L0_SALES)
    assert {measure for _, measure in lines} == {"deleted_rows", "checksum.is_deleted"}
    assert (CHANGED_DAY, "checksum.is_deleted") in lines
    (deleted,) = [line for (_, measure), line in lines.items() if measure == "deleted_rows"]
    assert deleted["diff"] == "1"


@both_bindings
@pytest.mark.parametrize(
    ("name", "rows", "cause"), [("row gone", -1, "ingestion_gap"), ("row too many", 1, None)]
)
def test_a_wrong_number_of_rows_hides_the_checksums(
    stories: Stories, binding: str, name: str, rows: int, cause: str | None
) -> None:
    """Checksums always differ when the counts do, so they would only be noise.

    A row that only landing has is no gap of the ingestion.
    """
    _, (done,) = stories[name, binding]
    lines = failing(ran(done, 1), L0_SALES)
    assert set(lines) == {(CHANGED_DAY, "row_count"), (CHANGED_DAY, "amount_vnd")}
    assert lines[CHANGED_DAY, "row_count"]["diff"] == str(rows)
    assert Decimal(lines[CHANGED_DAY, "amount_vnd"]["diff"]) == rows * Decimal(
        int(CHANGED["gross"])
    )
    assert {line["root_cause"] for line in lines.values()} == {cause}


# --- the binding that is only compared ----------------------------------------------------------


@both_bindings
def test_the_other_binding_reports_partitions_but_writes_no_break(
    stories: Stories, binding: str
) -> None:
    project, (first, second) = stories["other binding", binding]
    first.ok()
    assert second.code == 1, second.text
    found = second.data["reconciliation"]
    assert {(key_of(x["partition"]), x["measure"]) for x in found["partitions"]} == GAP
    assert no_breaks(found)
    assert not (project.root / STORE).exists()


# --- files and the API --------------------------------------------------------------------------

FILE = "adspend_2026-01-02.csv"
LOST = {
    SPEND: "delete from {t} where spend_date = date '2026-01-02' and campaign_code = 'CP004'",
    TOUCH: "delete from {t} where touchpoint_id = 2",
}


@pytest.fixture(scope="module")
def others(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, Story]]:
    """The preferred binding of files and of APIs: load, recon, a row lost, recon."""
    pristine = create(tmp_path_factory.mktemp("recon-l0-others") / "pristine")
    kinds = {SPEND: ("file", L0_SPEND), TOUCH: ("api", L0_TOUCH)}

    def run(spec: str) -> Story:
        kind, name = kinds[spec]
        project = copy_of(pristine, f"others-{kind}")
        done = [project.json("ingest", "run", spec), recon(project, "--id", name)]
        where = relation(project, spec, str(done[0].ok()["binding"]), kind)
        execute(project, LOST[spec].format(t=where))
        return project, [*done, recon(project, "--id", name)]

    with ExitStack() as stack:
        stack.enter_context(demo_api(pristine))  # no case changes what the API shows
        yield parallel({spec: (lambda spec=spec: run(spec)) for spec in kinds})


@pytest.mark.parametrize(("spec", "name"), [(SPEND, L0_SPEND), (TOUCH, L0_TOUCH)])
def test_l0_of_files_and_apis_passes_after_ingestion(
    others: Results[str, Story], spec: str, name: str
) -> None:
    _, (load, first, _) = others[spec]
    assert load.ok()["reconciliation"]["partitions"] == []
    data = ran(first, 0)
    assert ids(data) == [name]
    assert no_breaks(data)


def test_a_row_lost_from_a_file_is_a_break_of_that_file(others: Results[str, Story]) -> None:
    project, (_, _, last) = others[SPEND]
    lines = failing(ran(last, 1), L0_SPEND)
    file = key_of({"source_file": FILE})
    assert set(lines) == {(file, "row_count"), (file, "spend_usd")}
    assert lines[file, "row_count"]["diff"] == "-1"
    assert set(broken(project)) == set(lines)


def test_a_row_lost_from_the_api_is_a_break_of_its_day(others: Results[str, Story]) -> None:
    project, (_, _, last) = others[TOUCH]
    (gone,) = [row for row in touch_rows(project) if row["touchpoint_id"] == 2]
    lines = failing(ran(last, 1), L0_TOUCH)
    day = key_of({"touched_at": gone["touched_at"].date().isoformat()})
    assert set(lines) == {(day, "row_count")}
    assert lines[day, "row_count"]["diff"] == "-1"
    assert set(broken(project)) == set(lines)
