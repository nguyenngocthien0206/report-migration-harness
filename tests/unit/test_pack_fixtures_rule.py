"""PCK-002 in `harness lint` (SPEC 14, 15.3): three fixtures per metric, incl. an edge case.

The SPEC has no field that marks a fixture as an edge case (Q-050), so `edge_cases` must not be
empty. Paths are relative to `metrics/`, and every fixture file of the metric's folder is listed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from packs_support import (
    FIXTURES,
    METRIC,
    add_sample,
    expect,
    fixture_text,
    lint_findings,
    located,
    replace_once,
    write,
)

BASIC = "  - fixtures/widget_total/basic.yaml\n"
BOUNDARY = "  - fixtures/widget_total/boundary.yaml\n"


@pytest.fixture
def root(project: Path) -> Path:
    add_sample(project)
    return project


def test_three_listed_fixtures_and_an_edge_case_pass(root: Path) -> None:
    assert not located(lint_findings(root), METRIC, "PCK-002")


@pytest.mark.parametrize("dropped", [1, 2, 3])
def test_fewer_than_three_fixtures_is_reported(root: Path, dropped: int) -> None:
    lines = [BOUNDARY, BASIC, "  - fixtures/widget_total/empty_day.yaml\n"][:dropped]
    for line in lines:
        replace_once(root, METRIC, line, "")
        (root / "packs/sample/metrics" / line.strip()[2:]).unlink()
    if dropped == 3:
        replace_once(root, METRIC, "fixtures:\n", "fixtures: []\n")
    expect(root, METRIC, "PCK-002", "3")


def test_listed_fixture_that_does_not_exist_is_reported(root: Path) -> None:
    (root / FIXTURES / "boundary.yaml").unlink()
    write(root, f"{FIXTURES}/zero.yaml", fixture_text([0], "[]"))
    replace_once(root, METRIC, BOUNDARY, "  - fixtures/widget_total/zero.yaml\n" + BOUNDARY)
    found = expect(root, METRIC, "V2/reference", "fixtures/widget_total/boundary.yaml")
    assert all("does not exist" in f.message for f in found)
    # Three listed fixtures still exist, so PCK-002 has nothing to say.
    assert not located(lint_findings(root), METRIC, "PCK-002")


def test_missing_fixtures_do_not_count_toward_three(root: Path) -> None:
    (root / FIXTURES / "basic.yaml").unlink()
    found = located(lint_findings(root), METRIC, "PCK-002")
    assert found
    assert any("basic.yaml" in f"{f.message}\n{f.hint}" for f in found)


def test_fixture_file_that_is_not_listed_is_reported(root: Path) -> None:
    write(root, f"{FIXTURES}/forgotten.yaml", fixture_text([4], "[]"))
    expect(root, METRIC, "PCK-002", "forgotten.yaml")


def test_fixture_listed_with_a_path_from_the_pack_root_is_not_found(root: Path) -> None:
    replace_once(root, METRIC, BASIC, "  - metrics/fixtures/widget_total/basic.yaml\n")
    expect(root, METRIC, "PCK-002", "basic.yaml")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("edge_cases:\n  - A day without widgets gives no row.\n", "edge_cases: []\n"),
    ],
)
def test_empty_edge_cases_is_reported(root: Path, old: str, new: str) -> None:
    replace_once(root, METRIC, old, new)
    expect(root, METRIC, "PCK-002", "edge_cases")


def test_fixture_of_another_metric_does_not_count(root: Path) -> None:
    write(root, "packs/sample/metrics/fixtures/other_metric/case.yaml", fixture_text([1], "[]"))
    assert not located(lint_findings(root), METRIC, "PCK-002", "case.yaml")


@pytest.mark.parametrize("metric", ["net_revenue", "orders_count"])
def test_example_metrics_pass(project: Path, metric: str) -> None:
    path = f"packs/retail-ecommerce/metrics/{metric}.yaml"
    findings = lint_findings(project, under="packs/retail-ecommerce/")
    assert not located(findings, path, "PCK-002")
