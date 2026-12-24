"""A ratio or derived metric may be coarser than its parts, with parts of other time columns.

A return rate per month divides what came back in the month by what was sold in it, and a stock
turnover per quarter divides quarterly totals. So a part of a finer grain is computed again from
its rows at the grain of the metric, its own rounding after that, through every level of parts; it
is never an average or a sum of finer results. Both full bindings must give the hand-computed rows
of `coarse_metrics.py`.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from coarse_metrics import COARSE, PERIOD, build_coarse, build_parts, coarse_ref
from semantic_support import (
    DEFAULT_BINDINGS,
    add_metric,
    example_copy,
    full_bindings,
    harness,
    metric,
)

from harness.core.project import Project
from harness.core.semantic import run as semantic_run
from harness.core.semantic.job import semantic_job
from harness.core.semantic.metrics import resolve
from harness.core.semantic.run import CaseResult, MetricsReport
from harness.errors import ConfigError

BINDINGS = full_bindings()
CASES = [(name, case) for name, (_, fixtures) in COARSE.items() for case in fixtures]


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, dict[str, Any]]]:
    """Every metric through every binding, one report per metric and binding.

    A metric that a binding refuses keeps its error, so that it fails only its own tests.
    """
    folder = tmp_path_factory.mktemp("semantic-coarse")
    root = example_copy(folder / "project")
    build_coarse(root)
    project = Project.load(root)
    found: dict[str, dict[str, Any]] = {}
    for binding in BINDINGS:
        for name in COARSE:
            try:
                metrics = [resolve(project, coarse_ref(name))]
                result: Any = semantic_run.test_metrics(
                    project, metrics, [binding], folder / "work" / name
                )
            except Exception as error:
                result = error
            found.setdefault(binding, {})[name] = result
    yield found


def result_of(reports: dict[str, dict[str, Any]], binding: str, name: str, case: str) -> CaseResult:
    report = reports[binding][name]
    if isinstance(report, Exception):
        raise report
    assert isinstance(report, MetricsReport)
    (found,) = [item for item in report.cases if item.case == case]
    return found


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize(("name", "case"), CASES)
def test_a_coarser_metric_gives_the_rows_computed_by_hand(
    reports: dict[str, dict[str, Any]], binding: str, name: str, case: str
) -> None:
    found = result_of(reports, binding, name, case)
    assert found.problems == (), (found.problems, found.rows)
    expected = COARSE[name][1][case]["expected"]
    # Row for row as well, so that this does not rest on the comparison of the harness alone.
    rows = [
        {key: _plain(value) for key, value in row.items()}
        for row in sorted(found.rows, key=lambda row: str(next(iter(row.values()))))
    ]
    assert rows == [{key: _plain(value) for key, value in row.items()} for row in expected]


def _plain(value: Any) -> Any:
    if isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        return Decimal(str(value)).normalize()
    return value


@pytest.mark.parametrize("name", ["month_returns_per_order", "quarter_score"])
def test_the_period_column_has_the_name_that_the_metric_gives_it(
    reports: dict[str, dict[str, Any]], name: str
) -> None:
    for binding in BINDINGS:
        case = next(iter(COARSE[name][1]))
        for row in result_of(reports, binding, name, case).rows:
            assert list(row) == [PERIOD, name], binding


def test_the_part_itself_keeps_its_own_grain(tmp_path: Path) -> None:
    """Resolving the coarser metric does not change the metric that it is built from."""
    root = example_copy(tmp_path / "project")
    build_coarse(root)
    project = Project.load(root)
    score = resolve(project, coarse_ref("quarter_score"))
    assert score.time_dimension == PERIOD
    assert resolve(project, coarse_ref("day_ticket")).metric.grain == "day"
    assert resolve(project, coarse_ref("day_amount")).metric.grain == "day"


def test_metrics_test_runs_a_coarser_metric_through_both_default_bindings(tmp_path: Path) -> None:
    """The command, not only the functions below it."""
    root = example_copy(tmp_path / "project")
    build_coarse(root)
    done = harness(root, "metrics", "test", "retail-ecommerce/month_returns_per_order")
    assert done.code == 0, done.text
    assert done.data["passed"] is True
    assert done.data["disagreements"] == []
    ran = {(case["binding"], case["case"]) for case in done.data["cases"]}
    cases = COARSE["month_returns_per_order"][1]
    assert ran == {(binding, case) for binding in DEFAULT_BINDINGS for case in cases}


# --- what is refused ------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def parts_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = example_copy(tmp_path_factory.mktemp("semantic-refused") / "project")
    build_parts(root)
    # A daily running total, and a daily ratio over it.
    amount = {"agg": "sum", "expr": "gross_amount_incl_tax"}
    add_metric(root, metric("running_amount", "cumulative", measure=amount), {})
    add_metric(root, metric("month_orders", "simple", grain="month", measure=COUNT), {})
    add_metric(
        root,
        metric("running_ticket", "ratio", numerator="running_amount", denominator="day_orders"),
        {},
    )
    return root


COUNT = {"agg": "count", "expr": "order_id"}
REFUSED: dict[str, tuple[dict[str, Any], tuple[str, ...]]] = {
    "a coarser numerator": (
        metric("bad", "ratio", numerator="month_orders", denominator="day_orders"),
        ("month_orders", "month", "day"),
    ),
    "a coarser part of a derived metric": (
        metric("bad", "derived", expression="month_orders + week_orders", grain="week"),
        ("month_orders", "month", "week"),
    ),
    "a cumulative part of a finer grain": (
        metric("bad", "ratio", numerator="running_amount", denominator="day_orders", grain="month"),
        ("running_amount", "cumulative"),
    ),
    "a cumulative part two levels down": (
        metric("bad", "derived", expression="running_ticket * 2", grain="quarter"),
        ("running_amount", "cumulative"),
    ),
    "two time columns and no name for the period": (
        metric("bad", "ratio", numerator="day_returned", denominator="day_orders", grain="month"),
        ("time_dimension", "order_date", "return_date"),
    ),
    "two time columns at the same grain": (
        metric("bad", "derived", expression="day_orders - day_returned"),
        ("time_dimension", "order_date", "return_date"),
    ),
}


def example_copy_of(source: Path, target: Path) -> Path:
    return Path(shutil.copytree(source, target / "project"))


def job_of(root: Path, name: str) -> Any:
    project = Project.load(root)
    return semantic_job(project, resolve(project, coarse_ref(name)), "duckdb")


@pytest.mark.parametrize("name", REFUSED)
def test_what_cannot_be_computed_again_is_a_config_error(
    parts_root: Path, tmp_path: Path, name: str
) -> None:
    root = example_copy_of(parts_root, tmp_path)
    definition, texts = REFUSED[name]
    add_metric(root, definition, {})
    with pytest.raises(ConfigError) as caught:
        job_of(root, "bad")
    message = str(caught.value)
    assert "bad.yaml" in message
    assert all(text in message for text in texts), message


def test_metrics_test_exits_2_on_a_coarser_part(parts_root: Path, tmp_path: Path) -> None:
    root = example_copy_of(parts_root, tmp_path)
    add_metric(root, REFUSED["a coarser numerator"][0], {})
    done = harness(root, "metrics", "test", "retail-ecommerce/bad")
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert "month_orders" in done.data["error"]["message"]


def test_a_cumulative_part_of_the_same_grain_is_allowed(parts_root: Path) -> None:
    assert job_of(parts_root, "running_ticket").metric == "running_ticket"


def test_parts_with_one_time_column_need_no_name_for_the_period(
    parts_root: Path, tmp_path: Path
) -> None:
    """Also when the metric is coarser: the period keeps the name of the shared column."""
    root = example_copy_of(parts_root, tmp_path)
    fields = {"numerator": "day_amount", "denominator": "day_orders", "grain": "month"}
    add_metric(root, metric("month_ticket", "ratio", **fields), {})
    project = Project.load(root)
    assert resolve(project, coarse_ref("month_ticket")).time_dimension == "order_date"
