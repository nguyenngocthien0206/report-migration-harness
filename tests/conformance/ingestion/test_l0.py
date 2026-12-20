"""L0 reconciliation: what is in landing equals what is in the source (SPEC 25.1, 30).

Solved when: SPEC 24 criterion 18 passes. MKT-001 (CSV drops) and MKT-002 (REST API) ingest through
both full bindings of their type with L0 green. The other half of the proof is here too: L0 turns
red, with exit code 1, for every way in which landing can differ from the source.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack
from decimal import Decimal
from typing import Any

import pytest
from estate_project import Project, Results, create, demo_api, parallel
from ingestion_support import (
    SALES,
    SPEND,
    TOUCH,
    Load,
    drops,
    full_bindings,
    ingest,
    read_table,
    relation,
    set_source,
    sha256,
    spend_rows,
    unchanged,
    write_target,
)

from estate.sources import DROPS

TYPES = {SALES: "database", SPEND: "file", TOUCH: "api"}
ROWS = {SALES: 2340, SPEND: 1325, TOUCH: 851}
PAIRS = [(spec, binding) for spec, kind in TYPES.items() for binding in full_bindings(kind)]
CRITERION_18 = [pair for pair in PAIRS if pair[0] != SALES]
BINDINGS = sorted({binding for _, binding in PAIRS})

type Loaded = dict[str, tuple[Project, dict[str, Load]]]
type Check = dict[str, Any]


def copy_of(project: Project, name: str) -> Project:
    return project.copy(project.root.with_name(name))


@pytest.fixture(scope="module")
def loaded(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Results[str, tuple[Project, dict[str, Load]]]]:
    """One project per binding, with every source that the binding can load."""
    pristine = create(tmp_path_factory.mktemp("l0") / "pristine")

    def run(binding: str) -> tuple[Project, dict[str, Load]]:
        project = copy_of(pristine, f"loaded-{binding}")
        specs = [spec for spec, name in PAIRS if name == binding]
        return project, {spec: ingest(project, spec, binding) for spec in specs}

    with ExitStack() as stack:
        # No case below changes the API, so every copy can read this one.
        stack.enter_context(demo_api(pristine))
        yield parallel({b: (lambda b=b: run(b)) for b in BINDINGS})


def reconciliation(load: Load) -> tuple[bool, list[Check]]:
    data = load.done.data["reconciliation"]
    assert data["level"] == "L0"
    assert data["checks"]
    assert data["passed"] == all(check["passed"] for check in data["checks"])
    return data["passed"], data["checks"]


def failed(load: Load) -> set[str]:
    """Checks that failed, of a run that must be red."""
    assert load.done.code == 1, load.done.text
    assert load.done.data["status"] == "failed"
    passed, checks = reconciliation(load)
    assert not passed
    return {check["check"] for check in checks if not check["passed"]}


def one(load: Load, name: str, scope: str = "") -> Check:
    found = [c for c in reconciliation(load)[1] if (c["check"], c["scope"]) == (name, scope)]
    assert len(found) == 1, f"{name} {scope}: {found}"
    return found[0]


# --- green ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("spec", "binding"), CRITERION_18)
def test_criterion_18_files_and_apis_ingest_with_l0_green(
    loaded: Results[str, tuple[Project, dict[str, Load]]], spec: str, binding: str
) -> None:
    load = loaded[binding][1][spec]
    assert load.rows == ROWS[spec]
    assert load.done.data["status"] == "ok"
    passed, checks = reconciliation(load)
    assert passed
    assert {"row_count", "checksum"} <= {check["check"] for check in checks}


@pytest.mark.parametrize(("spec", "binding"), PAIRS)
def test_l0_counts_both_sides(
    loaded: Results[str, tuple[Project, dict[str, Load]]], spec: str, binding: str
) -> None:
    load = loaded[binding][1][spec]
    load.done.ok()
    count = one(load, "row_count")
    assert (count["source"], count["landing"]) == (ROWS[spec], ROWS[spec])


@pytest.mark.parametrize("binding", full_bindings("file"))
def test_l0_of_files_covers_money_and_every_file(
    loaded: Results[str, tuple[Project, dict[str, Load]]], binding: str
) -> None:
    project, loads = loaded[binding]
    total = one(loads[SPEND], "control_total", "spend_usd")
    expected = sum((row["spend_usd"] for row in spend_rows(project)), Decimal())
    assert (Decimal(str(total["source"])), Decimal(str(total["landing"]))) == (expected, expected)
    checks = reconciliation(loads[SPEND])[1]
    shown = {c["scope"]: c["landing"] for c in checks if c["check"] == "file_checksum"}
    assert shown == {name: sha256(path) for name, path in drops(project).items()}


@pytest.mark.parametrize("binding", full_bindings("database"))
def test_l0_of_a_database_covers_cursor_deletes_and_money(
    loaded: Results[str, tuple[Project, dict[str, Load]]], binding: str
) -> None:
    load = loaded[binding][1][SALES]
    load.done.ok()
    names = {check["check"] for check in reconciliation(load)[1]}
    assert {"row_count", "control_total", "checksum", "max_cursor", "deleted_rows"} <= names
    (cursor,) = [c for c in reconciliation(load)[1] if c["check"] == "max_cursor"]
    assert str(cursor["landing"]).replace("T", " ").startswith("2026-07-02 23:59")


# --- red ------------------------------------------------------------------------------------------


def tamper(statement: str) -> Callable[[Project, str, str], None]:
    """Change landing without the harness. `{t}` is the landing table."""

    def change(project: Project, spec: str, binding: str) -> None:
        table = relation(project, spec, binding, TYPES[spec])
        write_target(project, *(s.format(t=table) for s in statement.split(";")))

    return change


def source(statement: str) -> Callable[[Project, str, str], None]:
    """Change the source in a way that the cursor does not show."""

    def change(project: Project, spec: str, binding: str) -> None:
        project.sql(statement)

    return change


# Rows with low keys are far below the watermark, so no incremental run reads them again.
# Two changes that cancel each other out leave every total as it was: only a checksum sees them.
RED: dict[str, tuple[str, Callable[[Project, str, str], None], set[str]]] = {
    "gap": (SALES, lambda project, spec, binding: project.mutate("--gap"), {"row_count"}),
    "source changed without the cursor": (
        SALES,
        source("update dbo.SalesOrder set AmountVND = AmountVND + 1 where OrderID = 20"),
        {"control_total"},
    ),
    "orders: value": (
        SALES,
        tamper("update {t} set amount_vnd = amount_vnd + 1 where order_id = 20"),
        {"control_total", "checksum"},
    ),
    "orders: values that cancel out": (
        SALES,
        tamper(
            "update {t} set amount_vnd = amount_vnd + 1 where order_id = 20;"
            "update {t} set amount_vnd = amount_vnd - 1 where order_id = 21"
        ),
        {"checksum"},
    ),
    "orders: swapped texts": (
        SALES,
        tamper("update {t} set region_code = 'HN' where region_code = 'HN ' and order_id < 100"),
        {"checksum"},
    ),
    "orders: row gone": (
        SALES,
        tamper("delete from {t} where order_id = 20"),
        {"row_count"},
    ),
    "orders: delete flag": (
        SALES,
        tamper("update {t} set is_deleted = not is_deleted where order_id = 20"),
        {"deleted_rows"},
    ),
    "spend: value": (
        SPEND,
        tamper(
            "update {t} set spend_usd = spend_usd + 0.01"
            " where spend_date = date '2026-01-02' and campaign_code = 'CP004'"
        ),
        {"control_total"},
    ),
    "spend: row gone": (
        SPEND,
        tamper("delete from {t} where spend_date = date '2026-01-02' and campaign_code = 'CP004'"),
        {"row_count"},
    ),
    "touchpoints: value": (
        TOUCH,
        tamper("update {t} set channel_code = 'WRONG' where touchpoint_id = 2"),
        {"checksum"},
    ),
    "touchpoints: null": (
        TOUCH,
        tamper("update {t} set campaign_id = null where touchpoint_id = 1"),
        {"checksum"},
    ),
    "touchpoints: row gone": (
        TOUCH,
        tamper("delete from {t} where touchpoint_id = 2"),
        {"row_count"},
    ),
}
RED_PAIRS = [
    (name, binding) for name, case in RED.items() for spec, binding in PAIRS if spec == case[0]
]


@pytest.fixture(scope="module")
def red(
    loaded: Results[str, tuple[Project, dict[str, Load]]],
) -> Results[tuple[str, str], tuple[Load, Load]]:
    """Landing after the change, and the run that must find it."""

    def run(name: str, binding: str) -> tuple[Load, Load]:
        spec, change, _ = RED[name]
        base, loads = loaded[binding]
        loads[spec].done.ok()
        project = copy_of(base, f"red-{list(RED).index(name)}-{binding}")
        change(project, spec, binding)
        table = read_table(project, relation(project, spec, binding, TYPES[spec]))
        return Load(loads[spec].done, table), ingest(project, spec, binding)

    return parallel({pair: (lambda pair=pair: run(*pair)) for pair in RED_PAIRS})


@pytest.mark.parametrize(("name", "binding"), RED_PAIRS)
def test_l0_is_red_when_landing_differs_from_the_source(
    red: Results[tuple[str, str], tuple[Load, Load]], name: str, binding: str
) -> None:
    before, after = red[name, binding]
    assert failed(after) >= RED[name][2]
    assert after.done.data["rows"]["loaded"] == 0
    # A check reports. It does not repair, or the next run would hide the problem.
    unchanged(before, after)


@pytest.mark.parametrize("binding", full_bindings("database"))
def test_the_gap_is_measured(
    red: Results[tuple[str, str], tuple[Load, Load]], binding: str
) -> None:
    """Five orders with an old `ModifiedAt` (`demo/README.md`)."""
    count = one(red["gap", binding][1], "row_count")
    assert (count["source"], count["landing"]) == (2345, 2340)


@pytest.mark.parametrize("binding", full_bindings("file"))
def test_a_file_changed_after_the_load(
    loaded: Results[str, tuple[Project, dict[str, Load]]], binding: str
) -> None:
    """Known by its name, the file is loaded again and replaces its rows.

    Known by its content, it is a second file. Landing then holds every key of that day twice, and
    the run must say so, through L0 or through `quality_on_land`.
    """
    project = copy_of(loaded[binding][0], f"file-{binding}")
    path = project.root / DROPS / "adspend_2026-01-02.csv"
    lines = path.read_text(encoding="utf-8").splitlines()
    fields = lines[1].split(",")
    lines[1] = ",".join([*fields[:2], "99999.99", *fields[3:]])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    by_name = ingest(copy_of(project, f"file-name-{binding}"), SPEND, binding)
    assert by_name.done.ok()["files"] == [path.name]
    assert reconciliation(by_name)[0]
    assert Decimal("99999.99") in {row["spend_usd"] for row in by_name.table.rows}

    set_source(project, SPEND, file_key=["checksum"])
    by_content = ingest(project, SPEND, binding)
    assert by_content.done.code == 1, by_content.done.text
    data = by_content.done.data
    assert data["status"] == "failed"
    assert not all(c["passed"] for c in [*data["reconciliation"]["checks"], *data["quality"]])
