"""V14, report parity: a report with other numbers than the old workbook is red (SPEC 11, 40.2).

Solved when: "`harness verify` includes a green V14", and the wrong reports of the plan are red: the
ARPU summed instead of divided, a store missing, an extra row, the UTC day instead of the local one,
a wrong top N and a pivot that nobody compares. Each run verifies one migration on its own copy,
with a right and a wrong report side by side (`v14_reports.py`).
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, Results, create, parallel
from v14_reports import (
    EXTRA_ROW_SQL,
    LOCAL_DAY,
    UTC_DAY,
    Report,
    arpu,
    products,
    recharges,
    revenue,
    turnover,
)
from verify_support import (
    ROOT,
    as_drafts,
    copy_the_rest,
    evidence,
    folder_of,
    git,
    schemas,
    steps,
    verify,
)

from harness.core.artifacts.migration import Manifest
from harness.core.artifacts.reporting import ReportSpec
from harness.core.governance.gate import project_judge
from harness.core.oracle import find_migration, oracle_hash
from harness.core.project import Project as HarnessProject

V14 = "V14"
WITHOUT_CH01 = "  and store_code <> 'CH01'\n"


@dataclass(frozen=True, slots=True)
class Case:
    """One verify: the reports that the manifest lists, and those it compares."""

    migration: str
    reports: Sequence[Report]
    compared: Sequence[Report] | None = None  # all of them when None

    @property
    def entries(self) -> list[dict[str, Any]]:
        chosen = self.reports if self.compared is None else self.compared
        return [report.entry() for report in chosen]


CASES = {
    "revenue": Case(
        "RET-001", [revenue("right"), revenue("extra_row", EXTRA_ROW_SQL, gating=False)]
    ),
    "extra row": Case("RET-001", [revenue("right"), revenue("extra_row", EXTRA_ROW_SQL)]),
    "pivot without an entry": Case("RET-001", [revenue("right")], []),
    "no report": Case("RET-001", []),
    "top n": Case("RET-002", [products("right", 20), products("top_ten", 10)]),
    "store missing": Case(
        "RET-003",
        [
            turnover("right"),
            turnover("with_totals", totals=True),
            turnover("less", WITHOUT_CH01),
        ],
    ),
    "arpu summed": Case("TEL-001", [arpu("right", summed=False), arpu("adds_up", summed=True)]),
    "utc day": Case("TEL-003", [recharges("right", LOCAL_DAY), recharges("by_utc", UTC_DAY)]),
}


@dataclass(frozen=True, slots=True)
class Outcome:
    project: Project
    case: Case
    done: Done

    @property
    def step(self) -> dict[str, Any]:
        """V14 of the evidence, which is valid as a whole."""
        return steps(evidence(self.project, self.done, self.case.migration))[V14]

    def about(self, name: str) -> list[dict[str, Any]]:
        """The findings that name one report or its entry."""
        (report,) = [item for item in self.case.reports if item.name == name]
        names = (f"`{report.name}`", report.id, report.file, f".{report.name}")
        return [
            finding
            for finding in self.step["findings"]
            if any(text in f"{finding['message']} {finding['location']} " for text in names)
        ]


def use(project: Project, case: Case) -> None:
    """Let the manifest of a migration list the reports of a case, and no others."""
    for report in case.reports:
        path = project.root / report.file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report.spec(), ensure_ascii=False), encoding="utf-8")

    def change(data: Any) -> None:
        data["reports"] = [report.file for report in case.reports]
        data["report_parity"] = case.entries

    project.edit(f"{folder_of(project.root, case.migration)}/migration.yaml", change)


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, Outcome]]:
    """Every case on a copy of its own, side by side."""
    folder = tmp_path_factory.mktemp("v14")
    try:
        pristine = create(folder / "pristine")
        copy_the_rest(pristine.root)
        as_drafts(pristine.root)
        git(pristine.root, "init", "-q", "-b", "main", "--template=")
        git(pristine.root, "add", "-A")
        git(pristine.root, "commit", "-q", "-m", "workspace")

        def job(name: str, case: Case) -> Callable[[], Outcome]:
            def run() -> Outcome:
                project = pristine.copy(folder / name.replace(" ", "-"))
                use(project, case)
                done = verify(project, "--steps", V14, migration=case.migration)
                return Outcome(project, case, done)

            return run

        yield parallel({name: job(name, case) for name, case in CASES.items()}, workers=4)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_reports_of_this_file_are_valid(name: str) -> None:
    """So that a red V14 below is about the numbers. Needs no verify."""
    for report in CASES[name].reports:
        assert ReportSpec.model_validate(report.spec()).id == report.id
    path = ROOT / folder_of(ROOT, CASES[name].migration) / "migration.yaml"
    data = dict(Project(ROOT).read(path.relative_to(ROOT).as_posix()))
    data["report_parity"] = CASES[name].entries
    assert len(Manifest.model_validate(data).report_parity) == len(CASES[name].entries)


# --- green ----------------------------------------------------------------------------------------

RIGHT = [
    (name, report.name)
    for name, case in CASES.items()
    for report in case.reports
    if case.compared is None and report.name in ("right", "with_totals")
]


@pytest.mark.parametrize(("name", "report"), RIGHT)
def test_a_report_with_the_numbers_of_the_workbook_has_no_finding(
    name: str, report: str, outcomes: Results[str, Outcome]
) -> None:
    """`with_totals` shows a grand total that the workbook lacks, which is no difference."""
    assert outcomes[name].about(report) == []


def test_v14_is_green_and_writes_its_report(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["revenue"]
    assert found.step["status"] == "pass", found.step
    assert found.step["artifacts"] == ["evidence/report-parity.md"]
    folder = found.project.root / folder_of(found.project.root, "RET-001")
    text = (folder / "evidence" / "report-parity.md").read_text(encoding="utf-8")
    assert text.startswith("<!-- generated by harness verify; do not edit -->")
    for word in ("pvtRevenue", "excel", "evidence", "`right`", "`extra_row`"):
        assert word in text, word


def test_v14_reads_the_sandbox_and_not_the_environment(outcomes: Results[str, Outcome]) -> None:
    """No mart was ever built in `dev_`, so a green V14 can only have read the sandbox."""
    found = outcomes["revenue"]
    assert found.step["status"] == "pass"
    assert not [name for name in schemas(found.project) if name.startswith("dev_marts")]


# --- red ------------------------------------------------------------------------------------------

# The case, the wrong report, and what the message must name.
WRONG = {
    "an extra row": ("extra row", "extra_row", "region=XX"),
    "a wrong top n": ("top n", "top_ten", "quantity_net"),
    "a missing store": ("store missing", "less", "CH01"),
    "an arpu that is added up": ("arpu summed", "adds_up", "arpu_thousand_vnd"),
    "the utc day": ("utc day", "by_utc", "2025-12-31"),
}


@pytest.mark.parametrize("name", sorted(WRONG))
def test_a_report_with_other_numbers_is_red(name: str, outcomes: Results[str, Outcome]) -> None:
    case, report, text = WRONG[name]
    found = outcomes[case]
    assert found.done.code == 1
    assert found.step["status"] == "fail"
    (finding,) = found.about(report)
    assert finding["severity"] == "error"
    assert finding["rule"].startswith("V14/")
    assert text in finding["message"], finding["message"]
    assert "Appendix D" in finding["hint"], "the hint sends the reader to the diagnosis order"


def test_only_the_wrong_report_makes_v14_red(outcomes: Results[str, Outcome]) -> None:
    for case, report, _ in WRONG.values():
        errors = [f for f in outcomes[case].step["findings"] if f["severity"] == "error"]
        assert errors == outcomes[case].about(report), case


def test_an_arpu_that_is_added_up_is_wrong_in_the_arpu_alone(
    outcomes: Results[str, Outcome],
) -> None:
    """Six months and the total. Revenue and subscribers do add up, so they stay right."""
    (finding,) = outcomes["arpu summed"].about("adds_up")
    assert "7 of 21" in finding["message"], finding["message"]


def test_a_difference_that_is_not_gating_is_a_warning(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["revenue"]
    (finding,) = found.about("extra_row")
    assert finding["severity"] == "warning"
    assert "region=XX" in finding["message"]
    assert found.step["status"] == "pass"
    assert found.done.code == 0
    page = found.project.root / folder_of(ROOT, "RET-001") / "evidence" / "report-parity.md"
    text = page.read_text(encoding="utf-8")
    assert "the owner of the test accepts this difference" in text, "whoever signs G3 reads it"


def test_a_pivot_that_nobody_compares_is_red(outcomes: Results[str, Outcome]) -> None:
    """A right report proves nothing until it is compared with what people saw."""
    found = outcomes["pivot without an entry"]
    assert found.step["status"] == "fail"
    errors = [f for f in found.step["findings"] if f["severity"] == "error"]
    assert errors and all(f["rule"].startswith("V14/") for f in errors)
    assert any("Doanh thu theo thang.xlsx" in f["message"] for f in errors), errors


def test_a_migration_without_a_report_skips_v14_with_a_note(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["no report"].step
    assert found["status"] == "skipped"
    assert "report" in found["note"]


# --- the approvals stay valid ---------------------------------------------------------------------


def overlaid(migration: str, change: Callable[[dict[str, Any]], None]) -> HarnessProject:
    """The repository with one manifest changed in memory; nothing is written."""
    project = HarnessProject.load(ROOT)
    path = f"{folder_of(ROOT, migration)}/migration.yaml"
    data = Project(ROOT).read(path)
    change(data)

    def read(name: str) -> str:
        if name == path:
            return json.dumps(data, ensure_ascii=False, default=str)
        return (ROOT / name).read_text(encoding="utf-8")

    return HarnessProject.build(ROOT, project.files, read)


def _reports(data: dict[str, Any]) -> None:
    data["reports"] = ["reports/retail/v14_right.report.yaml"]
    data["report_parity"] = [revenue("right").entry()]


def _no_reports(data: dict[str, Any]) -> None:
    data.pop("reports", None)
    data.pop("report_parity", None)


MIGRATIONS = sorted(path.name[:7] for path in (ROOT / "migrations").glob("*-*-*"))


@pytest.mark.parametrize("migration", MIGRATIONS)
def test_a_change_of_the_reports_keeps_g1_and_g2_valid(migration: str) -> None:
    """Both blocks are outside `oracle_hash` and outside the files that G1 and G2 signed."""
    shallow = git(ROOT, "rev-parse", "--is-shallow-repository").strip() == "true"
    now = dt.datetime(2026, 12, 28, tzinfo=dt.UTC)
    for change in (_reports, _no_reports):
        project = overlaid(migration, change)
        manifest = find_migration(project, migration)
        recorded = {
            str(entry["to"]): entry["oracle_hash"]
            for entry in manifest.data["history"]
            if entry.get("oracle_hash")
        }
        assert set(recorded) >= {"analyzed", "specified"}
        assert oracle_hash(project, manifest, "specified") == recorded["specified"]
        judge = project_judge(project, {}, now, forge=False)
        for gate in ("G1", "G2"):
            verdict = judge.verdict(manifest, gate)
            assert verdict is not None
            assert (verdict.status, list(verdict.changed)) == ("approved", []), verdict
            assert verdict.valid or shallow, verdict.problems


def test_a_change_of_the_parity_block_still_breaks_the_approval() -> None:
    """The control of the test above: the same method does see a protected change."""

    def change(data: dict[str, Any]) -> None:
        data["parity"]["measures"]["OrderCount"]["abs_tolerance"] = 5

    project = overlaid("RET-001", change)
    manifest = find_migration(project, "RET-001")
    recorded = [e["oracle_hash"] for e in manifest.data["history"] if e.get("oracle_hash")]
    assert oracle_hash(project, manifest, "specified") not in recorded


def test_the_workbooks_of_the_demo_are_where_the_entries_say() -> None:
    for case in CASES.values():
        for entry in case.entries:
            assert (ROOT / Path(entry["workbook"])).is_file()
