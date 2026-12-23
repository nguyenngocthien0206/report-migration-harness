"""What a metric query returns, for every metric type, through every full semantic binding.

SPEC 15.2: a metric is one canonical definition; SPEC 10: `sql_views` and `metricflow` are full
bindings and must give the same, fixture-expected rows. The synthetic metrics of
`semantic_metrics.py` cover simple (sum, count, count_distinct, avg, max), ratio, derived and
cumulative with and without a window, filters, parameters with defaults, rounding after the
aggregate, day, week and month grains, and a timestamp time dimension.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from semantic_metrics import SYNTHETIC, TYPES, build_synthetic, synthetic_ref
from semantic_support import example_copy, full_bindings

from harness.core.project import Project
from harness.core.semantic import run as semantic_run
from harness.core.semantic.fixtures import load_inputs
from harness.core.semantic.metrics import resolve
from harness.core.semantic.run import MetricsReport
from harness.interfaces import ExecContext

BINDINGS = full_bindings()


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    folder = tmp_path_factory.mktemp("semantic-synthetic")
    project = example_copy(folder / "project")
    build_synthetic(project)
    yield project


_reports: dict[str, MetricsReport] = {}


def report_of(root: Path, binding: str, work: Path) -> MetricsReport:
    """Every synthetic metric through one binding, run once per module."""
    if binding not in _reports:
        project = Project.load(root)
        metrics = [resolve(project, synthetic_ref(name)) for name in sorted(SYNTHETIC)]
        _reports[binding] = semantic_run.test_metrics(project, metrics, [binding], work / binding)
    return _reports[binding]


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("semantic-work")


def test_the_registry_has_two_full_semantic_bindings() -> None:
    """D-023: the semantic layer needs two full bindings; both run in this suite."""
    assert set(BINDINGS) >= {"sql_views", "metricflow"}, BINDINGS


def test_the_synthetic_metrics_cover_every_type() -> None:
    assert set(TYPES.values()) == {"simple", "ratio", "derived", "cumulative"}


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize("metric_id", sorted(SYNTHETIC))
def test_every_synthetic_fixture_gives_its_expected_rows(
    synthetic: Path, work: Path, binding: str, metric_id: str
) -> None:
    report = report_of(synthetic, binding, work)
    ref = synthetic_ref(metric_id)
    cases = [case for case in report.cases if case.metric == ref]
    assert sorted(case.case for case in cases) == sorted(SYNTHETIC[metric_id][1]), cases
    failed = {case.case: case.problems for case in cases if not case.passed}
    assert failed == {}, failed


def rows(report: MetricsReport, metric_id: str, case: str) -> list[dict[str, object]]:
    (found,) = [
        item
        for item in report.cases
        if item.metric == synthetic_ref(metric_id) and item.case == case
    ]
    return [dict(row) for row in found.rows]


# --- the rows themselves, not only the comparison ------------------------------------------------


@pytest.mark.parametrize("binding", BINDINGS)
def test_ratio_is_null_when_the_denominator_is_zero_or_missing(
    synthetic: Path, work: Path, binding: str
) -> None:
    found = rows(
        report_of(synthetic, binding, work), "pending_share", "zero_and_missing_denominator"
    )
    by_day = {row["order_date"]: row["pending_share"] for row in found}
    assert by_day == {
        "2026-02-01": Decimal("0.3"),
        "2026-02-02": None,
        "2026-02-03": None,
        "2026-02-05": None,
    }


@pytest.mark.parametrize("binding", BINDINGS)
def test_derived_spans_the_union_of_part_periods_and_a_missing_part_is_null(
    synthetic: Path, work: Path, binding: str
) -> None:
    found = rows(report_of(synthetic, binding, work), "settled_amount", "missing_parts")
    by_day = {row["order_date"]: row["settled_amount"] for row in found}
    assert set(by_day) == {"2026-02-01", "2026-02-02", "2026-02-03", "2026-02-05"}
    assert by_day["2026-02-03"] is None
    assert by_day["2026-02-05"] == -10


@pytest.mark.parametrize("binding", BINDINGS)
def test_cumulative_has_no_row_for_a_period_without_qualifying_rows(
    synthetic: Path, work: Path, binding: str
) -> None:
    report = report_of(synthetic, binding, work)
    days = [row["order_date"] for row in rows(report, "running_gross", "since_the_start")]
    assert days == ["2026-02-01", "2026-02-02", "2026-02-04"]
    windowed = {
        row["order_date"]: row["gross_3d"] for row in rows(report, "gross_3d", "trailing_window")
    }
    assert windowed == {"2026-02-01": 10, "2026-02-02": 30, "2026-02-04": 60, "2026-02-05": 90}


@pytest.mark.parametrize("binding", BINDINGS)
def test_count_distinct_counts_each_value_once_per_month(
    synthetic: Path, work: Path, binding: str
) -> None:
    found = rows(report_of(synthetic, binding, work), "active_regions", "by_month")
    assert found == [
        {"order_date": "2026-02-01", "active_regions": 2},
        {"order_date": "2026-03-01", "active_regions": 1},
    ]


@pytest.mark.parametrize("binding", BINDINGS)
def test_rounding_happens_after_the_aggregate(synthetic: Path, work: Path, binding: str) -> None:
    report = report_of(synthetic, binding, work)
    assert rows(report, "small_sum", "round_after_sum") == [
        {"order_date": "2026-02-01", "small_sum": Decimal("0.1")}
    ]
    assert rows(report, "avg_amount", "rounded_mean")[0]["avg_amount"] == Decimal("1.7")


@pytest.mark.parametrize("binding", BINDINGS)
def test_parameters_take_their_defaults(synthetic: Path, work: Path, binding: str) -> None:
    report = report_of(synthetic, binding, work)
    assert rows(report, "settled_orders", "default_leaves_pending_out")[0]["settled_orders"] == 2
    assert rows(report, "large_orders", "at_the_threshold")[0]["large_orders"] == 2


@pytest.mark.parametrize("binding", BINDINGS)
def test_day_grain_truncates_a_timestamp_and_week_grain_starts_on_monday(
    synthetic: Path, work: Path, binding: str
) -> None:
    report = report_of(synthetic, binding, work)
    assert rows(report, "orders_by_time", "timestamps_by_day") == [
        {"ordered_at": "2026-02-01", "orders_by_time": 2},
        {"ordered_at": "2026-02-02", "orders_by_time": 1},
    ]
    assert [row["order_date"] for row in rows(report, "weekly_orders", "iso_weeks")] == [
        "2026-01-26",
        "2026-02-02",
    ]


# --- the shape of a metric query ------------------------------------------------------------------


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize(
    "metric_id", ["gross_amount", "pending_share", "settled_amount", "gross_3d"]
)
def test_a_metric_query_returns_the_time_dimension_and_the_metric_columns(
    synthetic: Path, tmp_path: Path, binding: str, metric_id: str
) -> None:
    project = Project.load(synthetic)
    resolved = resolve(project, synthetic_ref(metric_id))
    out = tmp_path / "render"
    tool, job = semantic_run.render_metric(project, resolved, binding, out)
    first = resolved.fixtures[0]
    database = tmp_path / "data.duckdb"
    load_inputs(database, job, first.data, first.path)
    context = ExecContext(env="test", sandbox=f"duckdb:///{database}", root=project.root)
    result = tool.query(out, context, job.metric)
    assert tuple(result.columns) == ("order_date", metric_id)
    assert len(result.rows) == len(first.data.expected)


# --- the example project: the rounding quirk of RET-001 -------------------------------------------


@pytest.mark.parametrize("binding", BINDINGS)
def test_net_revenue_rounds_after_the_sum_277_not_278(tmp_path: Path, binding: str) -> None:
    """91 + 91 + 91 + 5 = 278 when each row rounds; the sum 277.27 rounds to 277."""
    root = example_copy(tmp_path / "project")
    project = Project.load(root)
    resolved = resolve(project, "retail-ecommerce/net_revenue@1")
    report = semantic_run.test_metrics(project, [resolved], [binding], tmp_path / "work")
    (case,) = [item for item in report.cases if item.case == "rounding_after_sum"]
    assert [dict(row) for row in case.rows] == [{"order_date": "2026-02-01", "net_revenue": 277}]
    assert case.passed, case.problems
