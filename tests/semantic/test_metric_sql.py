"""The SQL generated from a metric is canonical SQL (NEU-002, SPEC 7, 15.2).

`reference_sql` is generated, never hand-written; whatever the generator writes must pass the same
check as a transform. A metric whose own expressions leave the canonical catalog is a
configuration error: `harness metrics test|render` exit 2 and name the function.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from semantic_metrics import build_synthetic
from semantic_support import (
    ROOT,
    SQL_VIEWS,
    add_metric,
    example_copy,
    fixture,
    harness,
    metric,
    order,
)

from harness.core.project import Project
from harness.core.semantic.compile import base_sql, metric_sql, parameters
from harness.core.semantic.job import semantic_job
from harness.core.semantic.metrics import ResolvedMetric, resolve, resolve_all
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.files import catalog_of
from harness.errors import ConfigError


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    folder = tmp_path_factory.mktemp("semantic-sql")
    root = example_copy(folder / "project")
    build_synthetic(root)
    yield Project.load(root)


def context(project: Project, item: ResolvedMetric) -> SqlContext:
    columns: dict[str, str] = {}
    for entity in item.entities().values():
        columns |= entity.columns
    return SqlContext(
        path=item.path,
        layer="semantic",
        aliases=frozenset(item.entities()),
        parameters=frozenset(parameters(item)),
        functions=catalog_of(project),
        columns=columns,
    )


def assert_canonical(project: Project, items: list[ResolvedMetric]) -> None:
    assert items, "no metric to check"
    problems: dict[str, list[str]] = {}
    for item in items:
        texts = [metric_sql(item)]
        if item.metric.type in ("simple", "cumulative"):
            texts.append(base_sql(item))
        for text in texts:
            found = [f.message for f in check_sql(text, context(project, item))]
            if found:
                problems.setdefault(item.ref, []).extend(found)
    assert problems == {}, problems


def test_generated_sql_of_every_root_metric_is_canonical() -> None:
    project = Project.load(ROOT)  # read only
    assert_canonical(project, resolve_all(project))


def test_generated_sql_of_every_example_metric_is_canonical(tmp_path: Path) -> None:
    project = Project.load(example_copy(tmp_path / "project"))
    assert_canonical(project, resolve_all(project))


def test_generated_sql_of_every_synthetic_metric_is_canonical(synthetic: Project) -> None:
    assert_canonical(synthetic, resolve_all(synthetic))


def test_the_job_holds_sql_for_the_metric_and_each_part_parts_first(synthetic: Project) -> None:
    job = semantic_job(synthetic, resolve(synthetic, "retail-ecommerce/pending_share"), "duckdb")
    assert [item.id for item in job.metrics] == ["pending_amount", "gross_amount", "pending_share"]
    assert job.metric == "pending_share"
    assert [entity.name for entity in job.entities] == ["orders"]
    for item in job.metrics:
        assert "{{" not in item.sql
        assert ":include_pending" not in item.sql


def test_parameters_are_bound_to_their_defaults_in_the_job(synthetic: Project) -> None:
    job = semantic_job(synthetic, resolve(synthetic, "retail-ecommerce/large_orders"), "duckdb")
    (item,) = job.metrics
    assert item.parameters == {"min_amount": 100}
    assert ":min_amount" not in item.sql


# --- a metric outside the catalog -----------------------------------------------------------------

BAD: dict[str, dict[str, Any]] = {
    "vendor_function": {"measure": {"agg": "sum", "expr": "isnull(gross_amount_incl_tax, 0)"}},
    "vendor_filter": {
        "measure": {"agg": "count", "expr": "order_id"},
        "filters": ["nvl(status, 'x') <> 'cancelled'"],
    },
}
NAMED = {"vendor_function": "isnull", "vendor_filter": "nvl"}


def broken(tmp_path: Path, name: str) -> Path:
    root = example_copy(tmp_path / "project")
    definition = metric(name, "simple", **BAD[name])
    add_metric(root, definition, {"basic": fixture("One order.", [order(1, "2026-02-01")], [])})
    return root


@pytest.mark.parametrize("name", sorted(BAD))
def test_a_non_canonical_function_in_a_metric_is_a_config_error(tmp_path: Path, name: str) -> None:
    root = broken(tmp_path, name)
    project = Project.load(root)
    with pytest.raises(ConfigError) as caught:
        semantic_job(project, resolve(project, f"retail-ecommerce/{name}"), "duckdb")
    assert NAMED[name] in str(caught.value).lower()


@pytest.mark.parametrize("name", sorted(BAD))
def test_metrics_test_exits_2_on_a_non_canonical_function(tmp_path: Path, name: str) -> None:
    root = broken(tmp_path, name)
    done = harness(root, "metrics", "test", f"retail-ecommerce/{name}", "--binding", SQL_VIEWS)
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert NAMED[name] in done.data["error"]["message"].lower()


def test_metrics_render_exits_2_on_a_non_canonical_function(tmp_path: Path) -> None:
    root = broken(tmp_path, "vendor_function")
    done = harness(
        root, "metrics", "render", "retail-ecommerce/vendor_function", "--binding", SQL_VIEWS
    )
    assert done.code == 2, done.text
    assert "isnull" in done.data["error"]["message"].lower()
    assert not (root / "build" / "semantic" / SQL_VIEWS).exists() or not any(
        (root / "build" / "semantic" / SQL_VIEWS).rglob("*.sql")
    )
