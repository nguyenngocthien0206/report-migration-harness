"""Semantic conformance (SPEC 12 `conformance/semantic`, D-023, 24 criterion 7).

Every pack metric of the repository and of the example project gives the fixture-expected rows
through each full semantic binding, and the full bindings agree with each other on every fixture.
Parametrized over every registered full binding: a new full binding runs the same tests. Each
project is a copy, and each binding renders a metric once (MetricFlow parses a dbt project then).
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "semantic"))

from semantic_support import example_copy, full_bindings, root_copy  # noqa: E402

from harness.core.project import Project  # noqa: E402
from harness.core.semantic import run as semantic_run  # noqa: E402
from harness.core.semantic.fixtures import compare  # noqa: E402
from harness.core.semantic.metrics import resolve_all  # noqa: E402
from harness.core.semantic.run import CaseResult, MetricsReport  # noqa: E402

BINDINGS = full_bindings()
PROJECTS = {"root": ROOT, "examples": ROOT / "tests" / "fixtures" / "examples"}


def listed(folder: Path) -> list[str]:
    """`<pack>/<id>@<major>` of every metric file, read without the code under test."""
    found = []
    for path in sorted(folder.glob("packs/*/metrics/*.yaml")):
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
        found.append(f"{path.parts[-3]}/{data['id']}@{str(data['version']).split('.')[0]}")
    return sorted(found)


METRICS = [(name, ref) for name, folder in PROJECTS.items() for ref in listed(folder)]

_reports: dict[str, MetricsReport] = {}


@pytest.fixture(scope="module")
def work(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    yield tmp_path_factory.mktemp("semantic-conformance")


def copy_of(name: str, work: Path) -> Path:
    target = work / name / "project"
    if target.exists():
        return target
    return example_copy(target) if name == "examples" else root_copy(target)


def report(name: str, work: Path) -> MetricsReport:
    """Every metric of one project through every full binding, run once per module."""
    if name not in _reports:
        project = Project.load(copy_of(name, work))
        metrics = resolve_all(project)
        _reports[name] = semantic_run.test_metrics(project, metrics, BINDINGS, work / name / "run")
    return _reports[name]


def cases(found: MetricsReport, ref: str, binding: str) -> dict[str, CaseResult]:
    return {c.case: c for c in found.cases if c.metric == ref and c.binding == binding}


def test_both_projects_have_metrics_and_two_full_bindings_run() -> None:
    assert {name for name, _ in METRICS} == set(PROJECTS)
    assert len(BINDINGS) >= 2, BINDINGS


@pytest.mark.parametrize("name", sorted(PROJECTS))
def test_discovery_finds_every_metric_file(name: str, work: Path) -> None:
    project = Project.load(copy_of(name, work))
    assert [item.ref for item in resolve_all(project)] == listed(PROJECTS[name])


@pytest.mark.parametrize("binding", BINDINGS)
@pytest.mark.parametrize(("name", "ref"), METRICS)
def test_every_fixture_gives_its_expected_rows(
    name: str, ref: str, binding: str, work: Path
) -> None:
    found = report(name, work)
    project = Project.load(copy_of(name, work))
    (metric,) = [item for item in resolve_all(project) if item.ref == ref]
    by_case = cases(found, ref, binding)
    assert sorted(by_case) == sorted(f.case for f in metric.fixtures)
    failed = {case: list(item.problems) for case, item in by_case.items() if not item.passed}
    assert failed == {}


@pytest.mark.parametrize(("first", "second"), list(itertools.combinations(BINDINGS, 2)))
@pytest.mark.parametrize(("name", "ref"), METRICS)
def test_full_bindings_agree_on_every_fixture(
    name: str, ref: str, first: str, second: str, work: Path
) -> None:
    """Compared here from the rows, and as `metrics test` reports it."""
    found = report(name, work)
    project = Project.load(copy_of(name, work))
    (metric,) = [item for item in resolve_all(project) if item.ref == ref]
    left, right = cases(found, ref, first), cases(found, ref, second)
    for fixture in metric.fixtures:
        problems = compare(
            [dict(r) for r in left[fixture.case].rows],
            [dict(r) for r in right[fixture.case].rows],
            metric.metric.id,
            fixture.data.tolerance,
        )
        assert problems == [], (fixture.case, problems)
    assert [d for d in found.disagreements if d.metric == ref] == []
