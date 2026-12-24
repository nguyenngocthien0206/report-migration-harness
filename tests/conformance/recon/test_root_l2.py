"""The generated L2 of the root RET-001 replaces the one that was written by hand.

Until `industry-packs` no mart column named a metric, so `reconciliation` committed a hand-written
`rec.l2.retail.monthly_net_revenue`. The metrics of the retail pack now give the same recon: same
measures, same effect of the bridge, same numbers by month and region. `BY_HAND` is that file as it
was, under an id of its own, so that both run on the same tables of a copy of this repository.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from estate_project import Project, create
from recon_support import (
    L2,
    MART,
    Line,
    by_key,
    execute,
    failing,
    near,
    number,
    one_recon,
    query,
    ran,
    recon,
)

from harness.core.artifacts.operations import ReconSpec
from harness.core.loading import parse_yaml

HAND_ID = f"{L2}_before"
HAND_FILE = "reconciliations/retail/l2_before.recon.yaml"
BY_HAND = f"""\
id: {HAND_ID}
level: L2
description: Staging orders tie out to the mart after the cancelled and the deleted ones.
owner: retail-owner@example.com
severity: high
left: {{ref: in.sales.orders}}
right: {{ref: mart.retail.monthly_net_revenue}}
grain: [report_month, region]
left_grain_expr:
  report_month: format_year_month(order_date)
  region: region_code
counts: true
measures:
  - name: net_revenue
    left_expr: sum(gross_amount / 1.1)
    right_expr: sum(net_revenue)
    abs_tolerance: 0.5
    reason: The mart rounds to whole VND after the sum of each month and region.
  - name: order_count
    left_expr: count(*)
    right_expr: sum(order_count)
bridge:
  - name: cancelled_orders
    description: Cancelled orders are not revenue.
    predicate: order_status = 'cancelled'
    expected: reduces
  - name: deleted_orders
    description: Orders that the source deleted are no revenue. A cancelled one counts above.
    predicate: is_deleted
    expected: reduces
"""
MEASURES = {"net_revenue", "order_count"}


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    """This repository with the RET-001 mart in `dev`, and only the L2 of `BY_HAND` written down."""
    made = create(tmp_path_factory.mktemp("root-l2") / "pristine")
    path = made.root / HAND_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BY_HAND, encoding="utf-8")
    made.json("ingest", "run", "ing.salesdb.sales_order").ok()
    made.json("transform", "build", "tr.mart.retail.monthly_net_revenue").ok()
    yield made


@pytest.fixture(scope="module")
def result(project: Project) -> dict[str, Any]:
    """Both recons on the mart as built."""
    return both(project, 0)


def both(project: Project, code: int) -> dict[str, Any]:
    """The document of a run of each recon, by its id. Both must end with the exit code."""
    return {name: ran(recon(project, "--id", name), code) for name in (L2, HAND_ID)}


def lines(data: dict[str, Any], name: str) -> dict[tuple[str, str], Line]:
    """The lines of a recon by partition and measure."""
    return by_key(one_recon(data[name], name)["lines"])


def test_the_metrics_of_the_pack_give_the_recon(project: Project) -> None:
    """Without the metric of a column there would be no recon, or one with a `manual` entry."""
    made = project.json("recon", "generate").ok()
    assert L2 not in {item["id"] for item in made["manual"]}, made["manual"]
    path = project.root / f"build/recon/{L2}.recon.yaml"
    assert path.is_file(), "no L2 is generated: the columns of the mart name no metric"
    generated = ReconSpec.model_validate(parse_yaml(path.read_text(encoding="utf-8")).data)
    before = ReconSpec.model_validate(parse_yaml(BY_HAND).data)
    assert (generated.id, generated.level) == (L2, before.level)
    assert generated.grain == before.grain
    assert generated.counts == before.counts
    assert {measure.name for measure in generated.measures} == MEASURES
    old = {measure.name: measure for measure in before.measures}
    for measure in generated.measures:
        # A generated tolerance may be tighter, never wider.
        assert (measure.abs_tolerance or 0) <= (old[measure.name].abs_tolerance or 0), measure
        assert not measure.rel_tolerance, measure
    assert {item.expected for item in generated.bridge or []} == {"reduces"}


def test_both_recons_pass_on_the_mart_as_built(result: dict[str, Any]) -> None:
    for name in (L2, HAND_ID):
        assert one_recon(result[name], name)["passed"] is True, name
    assert set(lines(result, L2)) == set(lines(result, HAND_ID))


def effect(found: dict[tuple[str, str], Line]) -> dict[tuple[str, str], list[str]]:
    """What the bridge takes away, line by line, without the items that never take anything.

    The hand-written bridge may have an item for a filter that the default of the metric switches
    off, such as the one for pending orders. The generated bridge has none (Q-116).
    """
    width = max(len(line["bridge"]) for line in found.values())
    active = [
        index
        for index in range(width)
        if any(number(line["bridge"][index]["contribution"]) for line in bridged(found).values())
    ]
    return {
        key: [line["bridge"][index]["contribution"] for index in active]
        for key, line in bridged(found).items()
    }


def bridged(found: dict[tuple[str, str], Line]) -> dict[tuple[str, str], Line]:
    """The lines that a bridge explains: the measures, not the count of partitions."""
    return {key: line for key, line in found.items() if line["bridge"]}


def test_both_recons_compare_the_same_numbers(result: dict[str, Any]) -> None:
    """Totals by month and region on both sides, and what the bridge takes away, in its order."""
    generated, before = lines(result, L2), lines(result, HAND_ID)
    now, then = effect(generated), effect(before)
    assert set(now) == set(then)
    for key, old in before.items():
        new = generated[key]
        assert new["right"] == old["right"], key
        assert near(new["left"], number(old["left"]), new, old), key
    for key, taken in then.items():
        pair = (generated[key], before[key])
        assert len(taken) == 2, "cancelled orders, then the other deleted ones"
        assert len(now[key]) == 2, key
        for one, other in zip(now[key], taken, strict=True):
            assert near(one, number(other), *pair, *pair), key
    assert {name for _, name in then} == MEASURES


def test_both_recons_find_the_same_changed_row(project: Project) -> None:
    """One VND more in one row, and one order moved between two regions of a month."""
    copy = project.copy(project.root.with_name("changed"))
    execute(
        copy,
        f"update {MART} set net_revenue = net_revenue + 1"  # noqa: S608
        " where report_month = '2026-03' and region = 'HN'",
        f"update {MART} set order_count = order_count +"  # noqa: S608
        " case region when 'HN' then 1 else -1 end"
        " where report_month = '2026-04' and region in ('HN', 'DN')",
    )
    changed = query(copy, f"select count(*) from {MART} where report_month = '2026-03'")  # noqa: S608
    assert changed == [(3,)]
    data = both(copy, 1)
    generated, before = failing(data[L2], L2), failing(data[HAND_ID], HAND_ID)
    assert set(generated) == set(before)
    counts = {key for key in before if key[1] == "order_count"}
    assert len(counts) == 2
    assert {key[1] for key in before} == MEASURES
