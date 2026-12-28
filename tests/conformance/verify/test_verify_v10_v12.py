"""V10 security, V11 performance and V12 docs (SPEC 11, problem `agent-runtime`).

V10: a persona sees the same rows in the old report and in the new one. The right persona passes; a
persona whose `target_filter` shows other rows, or all rows, fails at V10 and at no other step.
V11: the budget of the manifest against measured seconds. V12: the texts that a reader needs.
Every scenario runs on its own copy of one workspace, side by side.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from persona_support import (
    HANOI,
    NO_FILTER,
    NOBODY,
    WRONG_REGION,
    as_procedure,
    mart_values,
    text_of,
    with_personas,
)
from verify_support import (
    AGENT_STEPS,
    CANONICAL,
    FOLDER,
    MANIFEST,
    MART_CONTRACT,
    MART_SQL,
    copy,
    edit_contract,
    evidence,
    findings,
    mart_property,
    replace_in,
    statuses,
    steps,
    verify,
    workspace,
)

CASES = ("h1_2026", "feb_boundary")
ON_BUILD = ("--steps", "V10-V12")
ANALYSIS = f"{FOLDER}/analysis.md"
SECURITY_TEXT = (
    "The workbook has no row-level filter: every reader sees all regions. "
    "The target keeps this. No personal data is in the output."
)
TINY, LARGE = 0.000001, 3600  # seconds: no build is that fast, and none here takes an hour


@dataclass(frozen=True, slots=True)
class Outcome:
    project: Project
    done: Done


def budget(project: Project, **limits: Any) -> None:
    def change(data: Any) -> None:
        data["performance"] = {"duckdb": limits}

    project.edit(MANIFEST, change)


def right_persona(project: Project) -> Done:
    as_procedure(project, [HANOI])
    return verify(project)


def wrong_target_filter(project: Project) -> Done:
    as_procedure(project, [HANOI, WRONG_REGION])
    return verify(project)


def no_target_filter(project: Project) -> Done:
    """The persona would see every region in the new report: the leak that V10 exists for."""
    as_procedure(project, [NO_FILTER])
    return verify(project, *ON_BUILD)


def persona_without_rows(project: Project) -> Done:
    as_procedure(project, [NOBODY])
    return verify(project, *ON_BUILD)


def masked_persona(project: Project) -> Done:
    """Net revenue is confidential (masking `hash`), and the persona compares other regions."""
    edit_contract(
        project,
        lambda data: mart_property(data, "net_revenue").update(classification="confidential"),
    )
    as_procedure(project, [WRONG_REGION, NO_FILTER])
    return verify(project, *ON_BUILD)


def persona_on_a_view(project: Project) -> Done:
    """The view has no parameter, so nobody can say what this user saw."""
    with_personas(project, [HANOI])
    return verify(project, *ON_BUILD)


def persona_on_a_snapshot(project: Project) -> Done:
    """A workbook snapshot holds the rows of everybody."""
    with_personas(project, [HANOI])

    def change(data: Any) -> None:
        data["legacy"]["oracle"]["mode"] = "workbook_snapshot"

    project.edit(MANIFEST, change)
    return verify(project, *ON_BUILD)


def without_personas_and_budget(project: Project) -> Done:
    def change(data: Any) -> None:
        data.pop("security", None)
        data.pop("performance", None)

    project.edit(MANIFEST, change)
    return verify(project, *ON_BUILD)


def over_the_budget(project: Project) -> Done:
    budget(project, max_seconds=TINY)
    return verify(project)


def within_the_budget(project: Project) -> Done:
    budget(project, max_seconds=LARGE, max_bytes_scanned=1)
    return verify(project, *ON_BUILD)


def empty_section(project: Project) -> Done:
    replace_in(project, ANALYSIS, SECURITY_TEXT, "<!-- who sees what -->\n\nTODO\n")
    return verify(project, "--steps", "V12")


def column_without_description(project: Project) -> Done:
    edit_contract(project, lambda data: mart_property(data, "order_count").pop("description"))
    return verify(project, "--steps", "V12")


def docs_after_a_failed_build(project: Project) -> Done:
    """The mart does not build, so nobody can compare a persona or measure a build; the texts can
    be judged all the same."""
    as_procedure(project, [HANOI])
    budget(project, max_seconds=LARGE)
    replace_in(project, MART_SQL, "    region_code as region,", "    no_such_column as region,")
    replace_in(project, ANALYSIS, SECURITY_TEXT, "TBD")
    return verify(project)


SCENARIOS: dict[str, Callable[[Project], Done]] = {
    "right persona": right_persona,
    "wrong target filter": wrong_target_filter,
    "no target filter": no_target_filter,
    "persona without rows": persona_without_rows,
    "masked persona": masked_persona,
    "persona on a view": persona_on_a_view,
    "persona on a snapshot": persona_on_a_snapshot,
    "nothing to check": without_personas_and_budget,
    "over the budget": over_the_budget,
    "within the budget": within_the_budget,
    "empty section": empty_section,
    "column without description": column_without_description,
    "docs after a failed build": docs_after_a_failed_build,
}


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "verify-v10-v12")


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Results[str, Outcome]:
    def run(name: str) -> Outcome:
        project = copy(pristine, f"{list(SCENARIOS).index(name):02d}")
        return Outcome(project, SCENARIOS[name](project))

    return parallel({name: (lambda name=name: run(name)) for name in SCENARIOS}, workers=4)


def document(outcomes: Results[str, Outcome], name: str) -> dict[str, Any]:
    found = outcomes[name]
    return evidence(found.project, found.done)


def errors(data: dict[str, Any], step: str) -> list[dict[str, Any]]:
    return [item for item in findings(data, step) if item["severity"] == "error"]


def test_no_step_waits_for_another_problem(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "right persona")
    assert list(statuses(data)) == list(CANONICAL)
    assert "skipped" not in statuses(data).values(), statuses(data)


# --- V10 ----------------------------------------------------------------------------------------


def test_the_right_persona_passes_every_step(outcomes: Results[str, Outcome]) -> None:
    """Also the proof that the fixture itself is sound: V1 to V9 hold for the procedure."""
    data = document(outcomes, "right persona")
    assert set(statuses(data).values()) == {"pass"}, statuses(data)
    assert findings(data, "V10") == []


def test_a_wrong_target_filter_fails_at_v10_and_nowhere_else(
    outcomes: Results[str, Outcome],
) -> None:
    data = document(outcomes, "wrong target filter")
    assert outcomes["wrong target filter"].done.code == 1
    assert {step for step, status in statuses(data).items() if status == "fail"} == {"V10"}
    assert "skipped" not in statuses(data).values()


def test_v10_names_the_persona_and_every_case_that_differs(
    outcomes: Results[str, Outcome],
) -> None:
    found = errors(document(outcomes, "wrong target filter"), "V10")
    assert {item["rule"] for item in found} == {"V10/persona"}
    for case in CASES:
        named = [f for f in found if WRONG_REGION["name"] in f["message"] and case in f["message"]]
        assert named, (case, found)
        assert all(item["hint"] for item in named)
    assert not [f for f in found if HANOI["name"] in f["message"]], "the right persona is blamed"


def test_a_persona_that_sees_more_than_before_fails(outcomes: Results[str, Outcome]) -> None:
    found = errors(document(outcomes, "no target filter"), "V10")
    assert {item["rule"] for item in found} == {"V10/persona"}
    assert NO_FILTER["name"] in found[0]["message"]


def test_a_persona_without_rows_proves_nothing_and_fails(
    outcomes: Results[str, Outcome],
) -> None:
    data = document(outcomes, "persona without rows")
    (finding,) = findings(data, "V10")
    assert (finding["rule"], finding["severity"]) == ("V10/empty", "error")
    assert NOBODY["name"] in finding["message"]
    assert steps(data)["V10"]["status"] == "fail", "two empty answers prove nothing"


def test_v10_masks_classified_values(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["masked persona"]
    data = evidence(found.project, found.done)
    step = steps(data)["V10"]
    assert step["status"] == "fail"
    values = mart_values(found.project, "net_revenue")
    assert len(values) > 10, "the mart has values to hide"
    shown = {value for value in values if value in text_of(step)}
    assert shown == set()
    folder = found.project.root / FOLDER / "evidence"
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        text = path.read_text(encoding="utf-8").replace(",", "")
        assert [value for value in values if value in text] == [], path.name


@pytest.mark.parametrize("name", ["persona on a view", "persona on a snapshot"])
def test_a_persona_the_oracle_cannot_play_fails(outcomes: Results[str, Outcome], name: str) -> None:
    """It must not pass silently: nobody compared what this user saw."""
    found = errors(document(outcomes, name), "V10")
    assert {item["rule"] for item in found} == {"V10/oracle"}
    assert HANOI["name"] in " ".join(item["message"] for item in found)


def test_without_personas_v10_passes_and_says_so(outcomes: Results[str, Outcome]) -> None:
    step = steps(document(outcomes, "nothing to check"))["V10"]
    assert (step["status"], step["findings"]) == ("pass", [])
    assert "no personas" in step["note"]


# --- V11 ----------------------------------------------------------------------------------------


def test_over_the_budget_fails_at_v11_and_nowhere_else(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "over the budget")
    assert {step for step, status in statuses(data).items() if status == "fail"} == {"V11"}
    (finding,) = errors(data, "V11")
    assert finding["rule"] == "V11/seconds"
    assert finding["hint"]
    assert "second" in finding["message"]


def test_within_the_budget_passes_and_bytes_are_not_measured(
    outcomes: Results[str, Outcome],
) -> None:
    """`max_bytes_scanned: 1` would fail if somebody compared it with a made-up number."""
    step = steps(document(outcomes, "within the budget"))["V11"]
    assert (step["status"], step["findings"]) == ("pass", [])
    assert "bytes" in step["note"]


def test_without_a_budget_v11_passes_and_says_so(outcomes: Results[str, Outcome]) -> None:
    step = steps(document(outcomes, "nothing to check"))["V11"]
    assert (step["status"], step["findings"]) == ("pass", [])
    assert "no budget" in step["note"]


# --- V12 ----------------------------------------------------------------------------------------


def test_an_empty_section_of_the_analysis_fails_v12(outcomes: Results[str, Outcome]) -> None:
    (finding,) = errors(document(outcomes, "empty section"), "V12")
    assert finding["rule"] == "V12/analysis"
    assert "Security" in finding["message"]
    assert finding["location"].startswith(ANALYSIS)


def test_a_column_without_description_fails_v12(outcomes: Results[str, Outcome]) -> None:
    (finding,) = errors(document(outcomes, "column without description"), "V12")
    assert finding["rule"] == "V12/description"
    assert "mart.retail.monthly_net_revenue" in finding["message"]
    assert "order_count" in finding["message"]
    assert finding["location"].startswith(MART_CONTRACT)


def test_v12_also_runs_after_a_failed_build(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "docs after a failed build")
    assert statuses(data)["V5"] == "fail"
    assert [item["rule"] for item in errors(data, "V12")] == ["V12/analysis"]
    for step in ("V10", "V11"):
        assert statuses(data)[step] == "skipped", "nothing was built that it could judge"
        assert findings(data, step) == []


def test_the_agent_steps_ran_in_every_scenario_that_selects_them(
    outcomes: Results[str, Outcome],
) -> None:
    for name in ("no target filter", "within the budget", "nothing to check"):
        data = document(outcomes, name)
        ran = {step for step, status in statuses(data).items() if status != "skipped"}
        assert ran == set(AGENT_STEPS), name
