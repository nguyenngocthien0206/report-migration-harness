"""TEL-002 SCD2 history and RET-003 periodic snapshot match their golden outputs (criterion 19).

The specs, contracts and SQL are test projects in `tests/fixtures/modeling`; the goldens and the
Python that computes them from the demo estate are in `tests/golden/modeling`. TEL-002 is loaded on
six dates with the tables as they were known on each; RET-003 is built once in full, and once as an
incremental merge in two loads.
"""

from __future__ import annotations

import csv
import datetime as dt
import shutil
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import pytest
from estate_project import Done, Project, Results, create, parallel
from estate_support import ROOT, built
from transform_support import (
    TARGET,
    Relation,
    Row,
    build,
    contract_problems,
    edit_transform,
    full_bindings,
    read,
    relation,
    row_hash,
)

from estate.data import Estate
from harness.core.registry import discover_bindings, is_installed

sys.path.insert(0, str(ROOT / "tests" / "golden" / "modeling"))

from modeling_goldens import (
    GOLDEN_STORES,
    LOAD_DATES,
    RET003,
    TEL002,
    csv_text,
    end_of_day,
    goldens,
    in_utc,
    ret003_rows,
    tel002_rows,
)

FIXTURES = ROOT / "tests" / "fixtures" / "modeling"
HISTORY = "tr.intermediate.telco.subscriber_status_history"
MONTHLY = "tr.mart.retail.inventory_monthly"
BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
# The first of the two loads ends here, with a March that was not final yet.
FIRST_LOAD = dt.date(2026, 3, 31)
NOT_COUNTED_YET = 7


def project_of(folder: Path, name: str) -> Project:
    """A project copy with one of the test projects on top."""
    project = create(folder / name, estate=False)
    shutil.copytree(FIXTURES / name, project.root, dirs_exist_ok=True)
    return project


def land(project: Project, table: str, columns: str, rows: Sequence[Sequence[object]]) -> None:
    """Replace a landing table of the target."""
    path = project.root / TARGET
    path.parent.mkdir(parents=True, exist_ok=True)
    marks = ", ".join("?" for _ in columns.split(", "))
    with duckdb.connect(str(path)) as connection:
        connection.execute(f"create schema if not exists {table.partition('.')[0]}")
        connection.execute(f"create or replace table {table} ({columns})")
        connection.executemany(
            f"insert into {table} values ({marks})",  # noqa: S608
            [list(row) for row in rows],
        )


def land_subscribers(project: Project, day: dt.date) -> None:
    """Subscribers and port-outs as they were known at the end of a day."""
    rows = built().tables["BssDB"]
    land(
        project,
        "dev_landing_bssdb.subscriber",
        "subscriber_id bigint, subscription_type varchar, activation_date date",
        [
            (row["SubscriberID"], row["SubscriptionType"], row["ActivationDate"])
            for row in rows["Subscriber"]
            if row["ActivationDate"] <= day
        ],
    )
    land(
        project,
        "dev_landing_bssdb.port_out",
        "port_out_id bigint, subscriber_id bigint, port_out_date date",
        [
            (row["PortOutID"], row["SubscriberID"], row["PortOutDate"])
            for row in rows["PortOut"]
            if row["PortOutDate"] <= day
        ],
    )


def land_inventory(project: Project, last: dt.date | None = None) -> None:
    """Stock snapshots up to a day; the ones of that day still miss some units."""
    land(
        project,
        "dev_landing_salesdb.inventory_snapshot",
        "snapshot_date date, store_id bigint, product_id bigint, quantity_on_hand bigint, "
        "unit_cost_vnd decimal(18,2)",
        [
            (
                row["SnapshotDate"],
                row["StoreID"],
                row["ProductID"],
                row["QuantityOnHand"] + (NOT_COUNTED_YET if row["SnapshotDate"] == last else 0),
                row["UnitCostVND"],
            )
            for row in built().rows("SalesDB", "InventorySnapshot")
            if last is None or row["SnapshotDate"] <= last
        ],
    )


def merged(data: Any) -> None:
    """The mart as an incremental merge that reads one month again."""
    data["materialization"] = "incremental"
    data["incremental"] = {
        "strategy": "merge",
        "unique_key": list(data["grain"]),
        "cursor": {"column": "snapshot_month_date", "lookback": {"value": 1, "unit": "month"}},
    }


@dataclass(frozen=True, slots=True)
class Built:
    """The runs of one test project, and the relation after each of them."""

    project: Project
    done: list[Done]
    after: list[Relation]


type Runs = Results[tuple[str, str], Built]


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Runs]:
    folder = tmp_path_factory.mktemp("modeling-goldens")
    tel002, ret003 = project_of(folder, "tel002"), project_of(folder, "ret003")

    def left(project: Project, name: str, binding: str, done: Done) -> Relation:
        found = read(project, relation(project, name, binding))
        assert found is not None, done.text
        return found

    def history(binding: str) -> Built:
        project = tel002.copy(folder / f"tel002-{binding}")
        found = Built(project, [], [])
        for day in LOAD_DATES:
            land_subscribers(project, day)
            run_at = end_of_day(day).isoformat()  # with its offset, +07:00
            found.done.append(build(project, HISTORY, binding=binding, run_at=run_at))
            found.after.append(left(project, HISTORY, binding, found.done[-1]))
        return found

    def monthly(binding: str, loads: Sequence[dt.date | None], incremental: bool) -> Built:
        project = ret003.copy(folder / f"ret003-{len(loads)}-{binding}")
        if incremental:
            edit_transform(project, MONTHLY, merged)
        found = Built(project, [], [])
        for last in loads:
            land_inventory(project, last)
            found.done.append(build(project, MONTHLY, binding=binding))
            found.after.append(left(project, MONTHLY, binding, found.done[-1]))
        return found

    jobs: dict[tuple[str, str], Callable[[], Built]] = {}
    for binding in (b for b in BINDINGS if INSTALLED[b]):
        jobs[binding, "tel002"] = partial(history, binding)
        jobs[binding, "full"] = partial(monthly, binding, (None,), False)
        jobs[binding, "merge"] = partial(monthly, binding, (FIRST_LOAD, None), True)
    yield parallel(jobs)
    shutil.rmtree(folder, ignore_errors=True)


def text_of(rows: Sequence[Row]) -> str:
    """Rows of a relation as golden text, in the order of the golden: its key columns."""
    names = list(rows[0])
    keys = ("subscriber_id", "valid_from", "snapshot_month_date", "store_id", "product_id")
    order = [name for name in keys if name in names]
    return csv_text(sorted(rows, key=lambda row: [row[name] for name in order]))


# --- the relations equal the goldens --------------------------------------------------------------


@pytest.mark.parametrize("binding", PARAMS)
def test_tel_002_scd2_history_matches_its_golden_output(runs: Runs, binding: str) -> None:
    found = runs[binding, "tel002"]
    for done in found.done:
        assert done.ok()["passed"] is True
    assert text_of(found.after[-1].rows) == TEL002.read_text(encoding="utf-8")
    assert contract_problems(found.project, HISTORY, found.after[-1]) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_tel_002_history_only_grows_and_never_rewrites_what_is_closed(
    runs: Runs, binding: str
) -> None:
    after = runs[binding, "tel002"].after
    for number, (old, new) in enumerate(pairwise(after), 1):
        closed = {row_hash(row) for row in old.rows if not row["is_current"]}
        assert closed <= {row_hash(row) for row in new.rows}, f"load {number + 1}"
        assert len(new.rows) >= len(old.rows)


@pytest.mark.parametrize("case", ["full", "merge"])
@pytest.mark.parametrize("binding", PARAMS)
def test_ret_003_periodic_snapshot_matches_its_golden_output(
    runs: Runs, binding: str, case: str
) -> None:
    found = runs[binding, case]
    for done in found.done:
        assert done.ok()["passed"] is True
    rows = found.after[-1].rows
    golden = [row for row in rows if row["store_id"] in GOLDEN_STORES]
    assert text_of(golden) == RET003.read_text(encoding="utf-8")
    # The golden holds three stores; the same Python gives the others.
    assert text_of(rows) == csv_text(ret003_rows(built(), stores=None))
    assert contract_problems(found.project, MONTHLY, found.after[-1]) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_ret_003_merge_replaces_the_month_that_was_not_final(runs: Runs, binding: str) -> None:
    """Otherwise the merge could equal the golden without ever updating a row."""
    first, last = runs[binding, "merge"].after
    march = FIRST_LOAD.replace(day=1)
    assert max(row["snapshot_month_date"] for row in first.rows) == march

    def units(found: Relation) -> int:
        return sum(r["quantity_on_hand"] for r in found.rows if r["snapshot_month_date"] == march)

    rows = sum(1 for row in first.rows if row["snapshot_month_date"] == march)
    assert units(first) == units(last) + NOT_COUNTED_YET * rows


# --- the goldens are right ------------------------------------------------------------------------


@pytest.mark.parametrize("path", [TEL002, RET003], ids=lambda path: path.stem)
def test_the_golden_is_what_the_estate_gives(path: Path) -> None:
    assert goldens(built())[path] == path.read_text(encoding="utf-8"), (
        "run `uv run python tests/golden/modeling/modeling_goldens.py --update-golden` and say why "
        "in PROGRESS.md"
    )


def test_the_tel_002_golden_agrees_with_the_daily_table_of_the_legacy() -> None:
    """`dbo.SubscriberDaily` holds the status of each night: a second source for the same facts."""
    with TEL002.open(encoding="utf-8", newline="") as stream:
        golden = list(csv.DictReader(stream))
    for day in LOAD_DATES:
        moment = in_utc(day).isoformat()
        shown = {
            (int(r["subscriber_id"]), r["subscription_type"], r["is_active"], r["churn_reason"])
            for r in golden
            if r["valid_from"] <= moment and (not r["valid_to"] or moment < r["valid_to"])
        }
        legacy = {
            (
                row["SubscriberID"],
                row["SubscriptionType"],
                str(row["IsActive"]).lower(),
                row["ChurnReason"] or "",
            )
            for row in built().rows("BssDB", "SubscriberDaily")
            if row["SnapshotDate"] == day
        }
        assert shown == legacy, day


def test_the_tel_002_golden_holds_the_port_outs_at_the_edges_of_the_months() -> None:
    """One on each of four days; a wrong bound moves it to another load."""
    edges = [dt.date(2026, 2, 1), dt.date(2026, 2, 28), dt.date(2026, 6, 1), dt.date(2026, 6, 30)]
    left = {row["SubscriberID"]: row["PortOutDate"] for row in built().rows("BssDB", "PortOut")}
    rows = tel002_rows(built())
    for edge in edges:
        numbers = {number for number, day in left.items() if day == edge}
        assert numbers, f"no port-out on {edge}"
        starts = {
            r["valid_from"] for r in rows if r["subscriber_id"] in numbers and r["churn_reason"]
        }
        assert starts == {in_utc(edge)}


def _one_day_late(estate: Estate) -> Estate:
    """`port_out_date < load date` instead of `<=`."""
    late = [
        row | {"PortOutDate": row["PortOutDate"] + dt.timedelta(days=1)}
        for row in estate.rows("BssDB", "PortOut")
    ]
    return replace(
        estate, tables=estate.tables | {"BssDB": estate.tables["BssDB"] | {"PortOut": late}}
    )


def test_a_wrong_bound_of_the_port_out_date_does_not_match_the_golden() -> None:
    assert csv_text(tel002_rows(_one_day_late(built()))) != TEL002.read_text(encoding="utf-8")
