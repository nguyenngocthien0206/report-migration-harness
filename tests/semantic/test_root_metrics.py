"""Solved when 1: `uv run harness metrics test --all` is green through both bindings for
`packs/core` and every pack metric that exists (SPEC 15.3, 15.4, 24 criterion 7).

Runs on a copy of what the command reads at the root (`harness.yaml`, `packs.lock`, `packs/`,
`platforms/`), so the repository's `build/` is never written. Metrics are discovered, not listed.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from semantic_support import DEFAULT_BINDINGS, ROOT, Done, harness, root_copy

from harness.core.project import Project
from harness.core.semantic.metrics import ResolvedMetric, resolve_all

TYPES = {"simple", "ratio", "derived", "cumulative"}


@dataclass(frozen=True, slots=True)
class Run:
    root: Path
    done: Done


@pytest.fixture(scope="module")
def metrics() -> list[ResolvedMetric]:
    return resolve_all(Project.load(ROOT))  # read only


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Run]:
    root = root_copy(tmp_path_factory.mktemp("root-metrics") / "project")
    yield Run(root, harness(root, "metrics", "test", "--all"))


def test_core_has_a_metric_of_every_type(metrics: list[ResolvedMetric]) -> None:
    core = [item for item in metrics if item.pack == "core"]
    assert {item.metric.type for item in core} == TYPES


def test_every_pack_metric_has_three_fixtures_or_more(metrics: list[ResolvedMetric]) -> None:
    """SPEC 15.3: at least three per metric (normal, boundary, edge case)."""
    assert metrics
    few = {item.ref: len(item.fixtures) for item in metrics if len(item.fixtures) < 3}
    assert few == {}


def test_every_pack_metric_is_listed_by_its_pack(metrics: list[ResolvedMetric]) -> None:
    project = Project.load(ROOT)
    for item in metrics:
        pack = project.artifacts[f"packs/{item.pack}/pack.yaml"].data
        assert item.metric.id in pack["provides"]["metrics"], item.ref


def test_metrics_test_all_is_green_through_both_default_bindings(run: Run) -> None:
    assert run.done.code == 0, run.done.text
    data = run.done.data
    assert data["passed"] is True
    assert data["bindings"] == DEFAULT_BINDINGS
    assert data["disagreements"] == []
    assert [c for c in data["cases"] if not c["passed"]] == []


def test_metrics_test_all_runs_every_fixture_of_every_metric_with_each_binding(
    run: Run, metrics: list[ResolvedMetric]
) -> None:
    found = sorted((c["metric"], c["case"], c["binding"]) for c in run.done.data["cases"])
    wanted = sorted(
        (item.ref, fixture.case, binding)
        for item in metrics
        for fixture in item.fixtures
        for binding in DEFAULT_BINDINGS
    )
    assert found == wanted


def test_metrics_test_leaves_the_repository_build_alone(run: Run) -> None:
    assert (run.root / "build" / "semantic" / "test").is_dir()
    assert run.root != ROOT
