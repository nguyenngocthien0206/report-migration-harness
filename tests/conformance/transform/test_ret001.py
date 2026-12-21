"""RET-001 built by every full transform binding (second "Solved when" bullet of `transforms`).

Solved when: the RET-001 mart builds identically with `plain_sql` and `dbt` and matches the demo's
RET-001 expected answer. The answer comes from `demo/estate/expected.py`, computed without SQL.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

import pytest
from estate_project import Done, Project, Results, parallel
from estate_support import built
from transform_fixtures import (
    MART,
    STAGING,
    TEST_TRANSFORMS,
)
from transform_support import (
    Relation,
    build,
    contract_problems,
    expected_rows,
    full_bindings,
    prefix,
    read,
    relation,
    same_rows,
    workspace,
)

from estate.catalog import REPORTS
from estate.expected import report
from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
CASE = "h1_2026"  # the case whose months cover every order of the estate (checked below)
COLUMNS = ("report_month", "region", "net_revenue", "order_count")


@dataclass(frozen=True, slots=True)
class Built:
    project: Project
    done: Done
    staging: Relation | None
    mart: Relation | None


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    # The test transforms are there too, so that building the mart by id must leave them alone.
    yield from workspace(tmp_path_factory, "transform-ret001")


@pytest.fixture(scope="module")
def runs(pristine: Project) -> Results[str, Built]:
    def run(binding: str) -> Built:
        project = pristine.copy(pristine.root.with_name(f"ret001-{binding}"))
        done = build(project, MART, binding=binding)
        return Built(
            project,
            done,
            read(project, f"{prefix(binding)}staging.stg_salesdb__sales_order"),
            read(project, f"{prefix(binding)}marts.mart_monthly_net_revenue"),
        )

    return parallel({b: (lambda b=b: run(b)) for b in BINDINGS if INSTALLED[b]})


def mart_of(runs: Results[str, Built], binding: str) -> Relation:
    found = runs[binding]
    found.done.ok()
    assert found.mart is not None, f"no mart in {prefix(binding)}marts: {found.done.text}"
    return found.mart


def expected_answer() -> list[dict[str, object]]:
    table = report(built(), "RET-001", CASE)
    assert table.columns == ("ReportMonth", "Region", "NetRevenue", "OrderCount")
    return [dict(zip(COLUMNS, row, strict=True)) for row in table.rows]


def test_the_case_covers_every_order_of_the_estate() -> None:
    (case,) = [c for c in REPORTS["RET-001"].cases if c.name == CASE]
    assert case.rows is not None
    months = {
        order["OrderDate"].strftime("%Y-%m") for order in built().rows("SalesDB", "SalesOrder")
    }
    assert all(case.rows.low <= month <= case.rows.high for month in months)  # type: ignore[operator]


def test_the_expected_answer_shows_every_quirk_of_the_legacy() -> None:
    """A mart that misses one rule of the legacy must differ from the answer."""
    answer = report(built(), "RET-001", CASE).rows
    for quirk in REPORTS["RET-001"].quirks:
        assert report(built(), "RET-001", CASE, (quirk.id,)).rows != answer, quirk.id


@pytest.mark.parametrize("binding", PARAMS)
def test_building_the_mart_by_id_builds_its_staging_first_and_nothing_else(
    runs: Results[str, Built], binding: str
) -> None:
    found = runs[binding]
    data = found.done.ok()
    assert [item["id"] for item in data["transforms"]] == [STAGING, MART]
    assert [item["relation"] for item in data["transforms"]] == [
        f"{prefix(binding)}staging.stg_salesdb__sales_order",
        f"{prefix(binding)}marts.mart_monthly_net_revenue",
    ]
    for name in TEST_TRANSFORMS:
        assert read(found.project, relation(found.project, name, binding)) is None, name


@pytest.mark.parametrize("binding", PARAMS)
def test_the_mart_matches_the_demo_answer_row_for_row(
    runs: Results[str, Built], binding: str
) -> None:
    mart = mart_of(runs, binding)
    assert mart.names == list(COLUMNS)
    shown = sorted((r["report_month"], r["region"]) for r in mart.rows)
    wanted = sorted((r["report_month"], r["region"]) for r in expected_answer())
    assert shown == wanted, "other months or regions than the legacy"
    by_key = {(r["report_month"], r["region"]): r for r in mart.rows}
    wrong = [
        (row, by_key[row["report_month"], row["region"]])
        for row in expected_answer()
        if Decimal(by_key[row["report_month"], row["region"]]["net_revenue"]) != row["net_revenue"]
        or by_key[row["report_month"], row["region"]]["order_count"] != row["order_count"]
    ]
    assert wrong == []


@pytest.mark.parametrize("binding", PARAMS)
def test_the_staging_relation_holds_the_cleaned_orders(
    runs: Results[str, Built], binding: str
) -> None:
    found = runs[binding]
    found.done.ok()
    assert found.staging is not None
    expected = expected_rows(found.project, STAGING)
    assert same_rows(found.staging.only(*expected[0]), expected) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_both_relations_satisfy_their_contracts(runs: Results[str, Built], binding: str) -> None:
    found = runs[binding]
    assert found.staging is not None
    assert contract_problems(found.project, STAGING, found.staging) == []
    assert contract_problems(found.project, MART, mart_of(runs, binding)) == []


def test_the_mart_and_its_staging_are_identical_across_bindings(runs: Results[str, Built]) -> None:
    usable = [b for b in BINDINGS if INSTALLED[b]]
    if len(usable) < 2:
        pytest.skip(f"only {usable} installed")
    marts = {b: mart_of(runs, b) for b in usable}
    stagings = {b: runs[b].staging for b in usable}
    first = usable[0]
    for binding in usable[1:]:
        assert marts[binding].columns == marts[first].columns
        assert marts[binding].hashes() == marts[first].hashes(), f"{binding} mart differs"
        left, right = stagings[first], stagings[binding]
        assert left is not None
        assert right is not None
        assert right.hashes() == left.hashes(), f"{binding} staging differs"
