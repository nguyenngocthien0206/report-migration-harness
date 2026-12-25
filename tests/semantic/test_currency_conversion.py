"""Metrics that convert money give the same hand-computed rows through both semantic bindings.

Solved when (`marketing-pack`): "Every metric of `marketing` passes its fixtures through both
semantic bindings". The metrics of the pack convert dollars into dong; here a synthetic pack shows
the rules one by one (`currency_metrics.py`): the rate of the right day, type and direction, null
and no partial sum where a rate is missing, amounts that are in the target currency already, and
ratios, derived and cumulative metrics on top. MetricFlow computes on its own, so a filter that
compares two timestamps must not be cut to days there.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from currency_metrics import CONVERTING, METRICS
from currency_rows import RATES, build, currency_ref
from estate_project import Results, parallel
from semantic_support import (
    DEFAULT_BINDINGS,
    PACK,
    add_metric,
    example_copy,
    full_bindings,
    harness,
    read_yaml,
)

from harness.core.project import Project
from harness.core.semantic import run as semantic_run
from harness.core.semantic.metrics import resolve
from harness.core.semantic.run import CaseResult, MetricsReport

BINDINGS = full_bindings()
CASES = [(name, case) for name, (_, fixtures) in METRICS.items() for case in fixtures]
TESTED = [name for name, (_, fixtures) in METRICS.items() if fixtures]
CONSTRUCT = "currency conversion"

type Reports = Results[tuple[str, str], MetricsReport]


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The example project with the synthetic metrics."""
    project = example_copy(tmp_path_factory.mktemp("semantic-currency") / "project")
    build(project, METRICS)
    return project


@pytest.fixture(scope="module")
def reports(root: Path) -> Iterator[Reports]:
    """Every metric through every binding. A metric that a binding refuses fails its own tests."""

    def run(binding: str, name: str) -> MetricsReport:
        project = Project.load(root)
        work = root.with_name("work") / binding / name
        return semantic_run.test_metrics(
            project, [resolve(project, currency_ref(name))], [binding], work
        )

    keys = [(binding, name) for binding in BINDINGS for name in TESTED]
    # One after the other: a binding may keep state in this process.
    yield parallel({key: (lambda key=key: run(*key)) for key in keys}, workers=1)


def result_of(reports: Reports, binding: str, name: str, case: str) -> CaseResult:
    (found,) = [item for item in reports[binding, name].cases if item.case == case]
    return found


def plain(value: Any) -> Any:
    if isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        return Decimal(str(value)).normalize() + 0
    return value


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize(("name", "case"), CASES)
def test_a_converted_metric_gives_the_rows_computed_by_hand(
    reports: Reports, binding: str, name: str, case: str
) -> None:
    found = result_of(reports, binding, name, case)
    assert found.problems == (), (found.problems, found.rows)
    # Row for row as well, so that this does not rest on the comparison of the harness alone.
    rows = [
        {key: plain(value) for key, value in row.items()}
        for row in sorted(found.rows, key=lambda row: str(next(iter(row.values()))))
    ]
    expected = METRICS[name][1][case]["expected"]
    assert rows == [{key: plain(value) for key, value in row.items()} for row in expected]


def test_metrics_test_runs_a_conversion_through_both_default_bindings(root: Path) -> None:
    """The command, not only the functions below it."""
    done = harness(root, "metrics", "test", "retail-ecommerce/fee_share")
    assert done.code == 0, done.text
    assert done.data["passed"] is True
    assert done.data["disagreements"] == []
    ran = {(case["binding"], case["case"]) for case in done.data["cases"]}
    assert ran == {(b, case) for b in DEFAULT_BINDINGS for case in METRICS["fee_share"][1]}


@pytest.mark.parametrize("name", ["paid_vnd", "fee_share"])
def test_the_rate_entity_is_one_that_the_metric_reads(root: Path, name: str) -> None:
    """Once, also when two parts convert."""
    found = resolve(Project.load(root), currency_ref(name)).entities()
    wanted = {"paid_vnd": {"payments", RATES}, "fee_share": {"payments", "fees", RATES}}
    assert set(found) == wanted[name]


# --- a pack that the harness refuses, not a wrong number ------------------------------------------


def test_a_missing_rate_entity_is_a_config_error(tmp_path: Path) -> None:
    root = example_copy(tmp_path / "project")
    build(root, METRICS)
    definition, _ = METRICS["paid_vnd"]
    currency = definition["currency"]
    convert = currency["convert"] | {"entity": "nowhere"}
    changed = definition | {"id": "bad", "currency": currency | {"convert": convert}}
    add_metric(root, changed, {})
    done = harness(root, "metrics", "test", "retail-ecommerce/bad")
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert "nowhere" in done.data["error"]["message"]


# --- Ossie cannot say it, so it says so -----------------------------------------------------------


def test_ossie_lists_the_conversion_of_a_metric_and_of_its_parts(
    root: Path, tmp_path: Path
) -> None:
    """Silently dropped, the export would add dollars and dong (D-004)."""
    expected = {
        "paid_vnd": {"paid_vnd"},
        "running_vnd": {"running_vnd"},
        "fee_share": {"fees_vnd", "paid_vnd"},
        "touched_before": set(),
    }
    assert {name for name in expected if name in CONVERTING} == {"paid_vnd", "running_vnd"}
    for name, converting in expected.items():
        out = tmp_path / name
        done = harness(
            root, "metrics", "render", currency_ref(name), "--binding", "ossie", "--out", str(out)
        )
        assert done.code == 0, done.text
        entries = read_yaml(out / "unsupported.yaml")["unsupported"]
        listed = [item for item in entries if item["construct"] == CONSTRUCT]
        assert {item["metric"] for item in listed} == {currency_ref(item) for item in converting}
        assert len(listed) == len(converting)
        for item in listed:
            assert "VND" in item["detail"] and RATES in item["detail"], item


def test_lint_accepts_the_synthetic_pack(root: Path) -> None:
    """So the rules above are tested on metrics that a pack may have, but for their few fixtures."""
    done = harness(root, "lint")
    mine = {f"{PACK}/metrics/{name}.yaml" for name in METRICS}
    found = [f for f in done.data["findings"] if f["location"].partition(":")[0] in mine]
    assert {f["rule"] for f in found if f["severity"] == "error"} <= {"PCK-002"}, found
