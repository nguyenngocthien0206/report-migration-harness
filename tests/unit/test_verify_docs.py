"""V12 `docs_step`: the analysis has content and every description is there (files only)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from git_repo import ANALYSIS, INPUT, LANDING, LEGACY, MART, SYSTEM, TARGET
from harness.core.oracle import find_migration
from harness.core.project import Project
from harness.core.verify.docs import docs_step
from harness.core.verify.steps import StepResult
from standards_support import apply_patch

SECTIONS = (
    "Purpose",
    "Business rules",
    "Workbook logic",
    "Column mapping",
    "Lineage",
    "Distribution",
    "Security",
    "Risks and open questions",
    "Parity diagnosis log",
)


def run(root: Path) -> StepResult:
    project = Project.load(root)
    return docs_step(project, find_migration(project, "RET-001"))


def found(step: StepResult) -> list[tuple[str, str]]:
    return [(item.rule, item.severity) for item in step.findings]


def set_body(root: Path, section: str, body: str) -> None:
    """Replace everything between a `##` heading and the next one."""
    path = root / ANALYSIS
    text, count = re.subn(
        rf"(?ms)^(## {re.escape(section)}\n).*?(?=^## |\Z)",
        lambda match: f"{match[1]}{body}\n",
        path.read_text(encoding="utf-8"),
    )
    assert count == 1, section
    path.write_text(text, encoding="utf-8")


def test_the_example_project_passes(project: Path) -> None:
    step = run(project)
    assert (step.id, step.status, step.findings) == ("V12", "pass", [])


def test_a_missing_analysis_fails(project: Path) -> None:
    (project / ANALYSIS).unlink()
    step = run(project)
    assert step.status == "fail"
    assert set(found(step)) == {("V12/analysis", "error")}


@pytest.mark.parametrize("section", SECTIONS)
def test_a_missing_section_fails_and_is_named(project: Path, section: str) -> None:
    path = project / ANALYSIS
    text = path.read_text(encoding="utf-8")
    assert text.count(f"\n## {section}\n") == 1
    path.write_text(text.replace(f"\n## {section}\n", "\n## Something else\n"), encoding="utf-8")
    (finding,) = run(project).findings
    assert (finding.rule, finding.severity) == ("V12/analysis", "error")
    assert section in finding.message
    assert finding.hint


@pytest.mark.parametrize(
    "body",
    ["", "\n\n", "<!-- explain the rules -->", "TODO", "TBD", "...", "<!--\nTODO\n-->\n\n- TODO"],
    ids=["nothing", "blank lines", "comment", "todo", "tbd", "dots", "comment and todo"],
)
def test_a_section_without_content_fails(project: Path, body: str) -> None:
    set_body(project, "Lineage", body)
    (finding,) = run(project).findings
    assert finding.rule == "V12/analysis"
    assert "Lineage" in finding.message


@pytest.mark.parametrize(
    "body",
    ["None found.", "- TODO after cutover: ask finance about pending orders.", "### By month\nx"],
    ids=["none found", "a sentence with the word", "a heading below"],
)
def test_a_short_section_with_content_passes(project: Path, body: str) -> None:
    """The step looks for a missing answer, not for a word."""
    set_body(project, "Lineage", body)
    assert run(project).findings == []


@pytest.mark.parametrize(
    ("file", "path", "names"),
    [
        (TARGET, "description.purpose", ["mart.retail.monthly_net_revenue"]),
        (INPUT, "description.purpose", ["in.sales.orders"]),
        (LANDING, "description.purpose", ["land.sales.sales_order"]),
        (
            TARGET,
            "schema[0].properties[0].description",
            ["mart.retail.monthly_net_revenue", "report_month"],
        ),
        (INPUT, "schema[0].properties[4].description", ["in.sales.orders", "customer_id"]),
        (LANDING, "schema[0].properties[0].description", ["land.sales.sales_order", "order_id"]),
        (MART, "description", ["tr.mart.retail.monthly_net_revenue"]),
    ],
)
def test_a_missing_description_fails_and_is_named(
    project: Path, file: str, path: str, names: list[str]
) -> None:
    apply_patch(project, [{"file": file, "remove": path}])
    (finding,) = run(project).findings
    assert (finding.rule, finding.severity) == ("V12/description", "error")
    assert all(name in finding.message for name in names), finding.message
    assert finding.location.partition(":")[0] == file


def test_a_blank_description_is_no_description(project: Path) -> None:
    path = "schema[0].properties[1].description"
    apply_patch(project, [{"file": TARGET, "set": path, "value": "  "}])
    (finding,) = run(project).findings
    assert finding.rule == "V12/description"


def test_every_problem_is_reported_in_one_run(project: Path) -> None:
    set_body(project, "Purpose", "TODO")
    set_body(project, "Security", "")
    apply_patch(project, [{"file": MART, "remove": "description"}])
    rules = sorted(item.rule for item in run(project).findings)
    assert rules == ["V12/analysis", "V12/analysis", "V12/description"]


@pytest.mark.parametrize("file", [SYSTEM, LEGACY])
def test_contracts_of_the_old_side_are_not_judged(project: Path, file: str) -> None:
    """V12 checks what the migration delivers; standards check the rest."""
    apply_patch(project, [{"file": file, "remove": "schema[0].properties[0].description"}])
    assert run(project).findings == []
