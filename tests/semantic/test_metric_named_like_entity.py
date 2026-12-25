"""A metric may have the name of its entity, as `marketing/conversions` counts `conversions`.

SPEC 15.2 names metrics and reference entities apart, so no binding may mix the two up: a view
`metrics.orders` that reads `orders` must read the entity and never itself.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from semantic_support import (
    DEFAULT_BINDINGS,
    add_metric,
    example_copy,
    fixture,
    full_bindings,
    harness,
    metric,
    order,
    with_root_catalog,
)

from harness.core.project import Project
from harness.core.semantic import run as semantic_run
from harness.core.semantic.metrics import resolve

DAY, NEXT = "2026-02-01", "2026-02-02"
ROWS = [order(1, DAY, 30), order(2, DAY, 70, status="pending"), order(3, NEXT, 5)]
METRICS: dict[str, tuple[dict[str, Any], dict[str, float | None]]] = {
    "orders": (
        metric("orders", "simple", measure={"agg": "count", "expr": "order_id"}),
        {DAY: 2, NEXT: 1},
    ),
    "pending_orders": (
        metric(
            "pending_orders",
            "simple",
            measure={"agg": "count", "expr": "order_id"},
            filters=["status = 'pending'"],
        ),
        {DAY: 1},
    ),
    # The metric of that name as a part, next to another part that reads the entity.
    "pending_orders_share": (
        metric("pending_orders_share", "ratio", numerator="pending_orders", denominator="orders"),
        {DAY: 0.5, NEXT: None},
    ),
}


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    project = example_copy(tmp_path_factory.mktemp("same-name") / "project")
    with_root_catalog(project)
    for name, (definition, values) in METRICS.items():
        expected = [{"order_date": day, name: value} for day, value in values.items()]
        add_metric(project, definition, {"basic": fixture("Two days.", ROWS, expected)})
    yield project


@pytest.mark.parametrize("binding", full_bindings())
@pytest.mark.parametrize("name", METRICS)
def test_a_metric_with_the_name_of_its_entity_reads_the_entity(
    root: Path, tmp_path: Path, binding: str, name: str
) -> None:
    project = Project.load(root)
    found = resolve(project, f"retail-ecommerce/{name}@1")
    report = semantic_run.test_metrics(project, [found], [binding], tmp_path)
    (case,) = report.cases
    assert case.passed, case.problems


def test_metrics_test_runs_it_through_both_default_bindings(root: Path) -> None:
    done = harness(root, "metrics", "test", "retail-ecommerce/orders")
    assert done.code == 0, done.text
    assert {case["binding"] for case in done.data["cases"]} == set(DEFAULT_BINDINGS)
