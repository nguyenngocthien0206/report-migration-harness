"""PCK-002 in `harness lint` (SPEC 14, 15.3): three fixtures per metric, incl. an edge case.

The SPEC has no field that marks a fixture as an edge case (Q-050), so `edge_cases` must not be
empty. Paths are relative to `metrics/`, and every fixture file of the metric's folder is listed.
Only distinct files of the metric's own folder `fixtures/<id>/` count toward three.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.interfaces import Finding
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


def test_unlisted_file_in_the_folder_of_another_metric_is_not_reported_here(root: Path) -> None:
    """Only the metric's own folder must be fully listed; another metric's files are not its."""
    write(root, "packs/sample/metrics/fixtures/other_metric/case.yaml", fixture_text([1], "[]"))
    assert not located(lint_findings(root), METRIC, "PCK-002")


# --- only distinct files of `fixtures/<id>/` count toward three -----------------------------------

EMPTY_DAY = "  - fixtures/widget_total/empty_day.yaml\n"


def lines_of(root: Path, file: str, line: str) -> list[int]:
    """The numbers of the lines of a file that are exactly this text (with its newline)."""
    lines = (root / file).read_text("utf-8").splitlines(keepends=True)
    return [number for number, text in enumerate(lines, 1) if text == line]


def count_findings(root: Path) -> list[Finding]:
    """The PCK-002 findings about the number of fixtures, at `fixtures:`."""
    (at,) = lines_of(root, METRIC, "fixtures:\n")
    found = located(lint_findings(root), METRIC, "PCK-002", "at least 3")
    assert all(f.location == f"{METRIC}:{at}" for f in found), found
    return found


def test_same_fixture_listed_three_times_is_reported_twice_and_counts_once(root: Path) -> None:
    replace_once(root, METRIC, BOUNDARY, BASIC)
    replace_once(root, METRIC, EMPTY_DAY, BASIC)
    (root / FIXTURES / "boundary.yaml").unlink()
    (root / FIXTURES / "empty_day.yaml").unlink()
    entries = lines_of(root, METRIC, BASIC)
    assert len(entries) == 3
    twice = located(lint_findings(root), METRIC, "PCK-002", "basic.yaml", "listed twice")
    assert sorted(f.location for f in twice) == [f"{METRIC}:{n}" for n in entries[1:]]
    (counted,) = count_findings(root)
    assert "has 1 fixture" in counted.message


def test_duplicate_entry_is_reported_even_with_three_distinct_fixtures(root: Path) -> None:
    replace_once(root, METRIC, EMPTY_DAY, EMPTY_DAY + BASIC)
    entries = lines_of(root, METRIC, BASIC)
    twice = located(lint_findings(root), METRIC, "PCK-002", "listed twice")
    assert [f.location for f in twice] == [f"{METRIC}:{entries[1]}"]
    assert count_findings(root) == []


def test_fixture_of_another_metric_is_reported_at_its_entry_and_does_not_count(
    root: Path,
) -> None:
    other = "  - fixtures/other/x.yaml\n"
    write(root, "packs/sample/metrics/fixtures/other/x.yaml", fixture_text([1], "[]"))
    replace_once(root, METRIC, BOUNDARY, other)
    (root / FIXTURES / "boundary.yaml").unlink()
    (entry,) = lines_of(root, METRIC, other)
    foreign = located(lint_findings(root), METRIC, "PCK-002", "fixtures/other/x.yaml")
    foreign = [f for f in foreign if "is not in `fixtures/widget_total/`" in f.message]
    assert [f.location for f in foreign] == [f"{METRIC}:{entry}"]
    (counted,) = count_findings(root)
    assert "has 2 fixture" in counted.message


def test_fixture_of_another_metric_next_to_three_own_ones_is_still_reported(root: Path) -> None:
    other = "  - fixtures/other/x.yaml\n"
    write(root, "packs/sample/metrics/fixtures/other/x.yaml", fixture_text([1], "[]"))
    replace_once(root, METRIC, EMPTY_DAY, EMPTY_DAY + other)
    (entry,) = lines_of(root, METRIC, other)
    found = located(lint_findings(root), METRIC, "PCK-002")
    assert [f.location for f in found] == [f"{METRIC}:{entry}"]
    assert "is not in `fixtures/widget_total/`" in found[0].message


def test_fixture_in_a_folder_whose_name_starts_with_the_id_does_not_count(root: Path) -> None:
    """`fixtures/widget_total_old/` is not `fixtures/widget_total/`."""
    other = "  - fixtures/widget_total_old/x.yaml\n"
    write(root, "packs/sample/metrics/fixtures/widget_total_old/x.yaml", fixture_text([1], "[]"))
    replace_once(root, METRIC, BOUNDARY, other)
    (root / FIXTURES / "boundary.yaml").unlink()
    (entry,) = lines_of(root, METRIC, other)
    foreign = located(lint_findings(root), METRIC, "PCK-002", "is not in `fixtures/widget_total/`")
    assert [f.location for f in foreign] == [f"{METRIC}:{entry}"]
    (counted,) = count_findings(root)
    assert "has 2 fixture" in counted.message


@pytest.mark.parametrize("metric", ["net_revenue", "orders_count"])
def test_example_metrics_pass(project: Path, metric: str) -> None:
    path = f"packs/retail-ecommerce/metrics/{metric}.yaml"
    findings = lint_findings(project, under="packs/retail-ecommerce/")
    assert not located(findings, path, "PCK-002")
