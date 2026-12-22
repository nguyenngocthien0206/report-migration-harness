"""Verify fails where it must (second "Solved when" of `verify-pipeline`), and keeps secrets.

Solved when: a missing column fails V6 with a hint; a failing quality rule fails V7. Also here:
pack checks as `custom` quality rules, rule severity, fail-fast of V1 to V5, and SEC-003.
Every scenario runs on its own copy of one workspace, side by side.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from verify_support import (
    CANONICAL,
    EVIDENCE,
    FAILING_SQL_RULE,
    FOLDER,
    LATER,
    MART,
    MART_SQL,
    MART_SQL_NAME,
    OWNERS,
    PACK_CHECK,
    SELECTED,
    WARNING_RULE,
    add_rule,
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

WORD = "kanari5b2d8"  # in the address of the database, and nowhere else
NET_REVENUE = "round(sum(gross_amount / 1.1), 0) as net_revenue"


@dataclass(frozen=True, slots=True)
class Outcome:
    project: Project
    done: Done


type Scenario = Callable[[Project], Done]


def v1_to_v7(project: Project) -> Done:
    return verify(project, "--steps", "V1-V7")


def missing_column(project: Project) -> Done:
    """The mart SQL no longer gives `order_count`; the GROUP BY stays valid."""
    replace_in(
        project, MART_SQL, f"{NET_REVENUE},\n    count(*) as order_count\n", f"{NET_REVENUE}\n"
    )
    return v1_to_v7(project)


def library_rule_fails(project: Project) -> Done:
    """`DN` is a region of the estate, so it becomes an invalid value."""

    def change(data: Any) -> None:
        (rule,) = [r for r in mart_property(data, "region")["quality"] if r["id"].endswith("valid")]
        assert rule["id"] == "mart_rev_region_valid"
        rule["arguments"]["validValues"] = ["HN", "HCM"]

    edit_contract(project, change)
    return v1_to_v7(project)


def sql_rule_fails(project: Project) -> Done:
    add_rule(project, FAILING_SQL_RULE)
    return v1_to_v7(project)


def warning_rule_fails(project: Project) -> Done:
    add_rule(project, WARNING_RULE)
    return v1_to_v7(project)


def pack_check_passes(project: Project) -> Done:
    add_rule(project, PACK_CHECK)
    return v1_to_v7(project)


def pack_check_fails(project: Project) -> Done:
    """Net revenue turns negative, which `core/non_negative` reports."""
    add_rule(project, PACK_CHECK)
    replace_in(project, MART_SQL, NET_REVENUE, f"-{NET_REVENUE}")
    return v1_to_v7(project)


def standards_fail(project: Project) -> Done:
    """NAM-001: a mart column that is not snake_case. No waiver covers it."""
    edit_contract(
        project, lambda data: mart_property(data, "order_count").update(name="OrderCount")
    )
    return v1_to_v7(project)


def vendor_function(project: Project) -> Done:
    """`isnull` is T-SQL, not a function of the canonical catalog."""
    replace_in(project, MART_SQL, "sum(gross_amount / 1.1)", "sum(isnull(gross_amount, 0) / 1.1)")
    return v1_to_v7(project)


def missing_column_build_only(project: Project) -> Done:
    """Without V6 selected, the unbuilt mart must still fail the run (spec-guardian blocker 1)."""
    replace_in(
        project, MART_SQL, f"{NET_REVENUE},\n    count(*) as order_count\n", f"{NET_REVENUE}\n"
    )
    return verify(project, "--steps", "V1-V5b")


def unknown_column(project: Project) -> Done:
    """A misspelled input column: the engine refuses the SELECT (spec-guardian blocker 2)."""
    replace_in(project, MART_SQL, "    region_code as region,", "    region_codex as region,")
    return v1_to_v7(project)


def failing_cast(project: Project) -> Done:
    """The SELECT describes fine, but a cast fails on the data when it runs."""
    replace_in(
        project,
        MART_SQL,
        "    region_code as region,",
        "    cast(cast(region_code as integer) as string) as region,",
    )
    return v1_to_v7(project)


def text_rule(project: Project) -> Done:
    """ODCS `type: text` describes a rule for humans; verify does not measure it."""
    add_rule(project, TEXT_RULE)
    return v1_to_v7(project)


def hidden_build(project: Project) -> Done:
    """V5 not selected: its failure must reach V6, the first selected step that needs it."""
    replace_in(
        project, MART_SQL, f"{NET_REVENUE},\n    count(*) as order_count\n", f"{NET_REVENUE}\n"
    )
    return verify(project, "--steps", "V6,V7")


def secret_address(project: Project) -> Done:
    """The address of salesdb comes from the environment and holds a word that is a secret.

    Default steps: everything, so V4 ingests with both bindings through that address.
    """
    folder = project.root.with_name(f"{project.root.name}-{WORD}")
    folder.mkdir()
    shutil.move(project.root / ".local/legacy/salesdb.duckdb", folder)
    return verify(project, env={"SALESDB_URL": f"duckdb:///{folder / 'salesdb.duckdb'}"})


SCENARIOS: dict[str, Scenario] = {
    "missing column": missing_column,
    "library rule": library_rule_fails,
    "sql rule": sql_rule_fails,
    "warning rule": warning_rule_fails,
    "pack check passes": pack_check_passes,
    "pack check fails": pack_check_fails,
    "standards": standards_fail,
    "vendor function": vendor_function,
    "secret": secret_address,
    "missing column, build only": missing_column_build_only,
    "unknown column": unknown_column,
    "failing cast": failing_cast,
    "text rule": text_rule,
    "hidden build": hidden_build,
}
TEXT_RULE = {
    "id": "mart_rev_text",
    "type": "text",
    "description": "Finance reviews the monthly totals before they are published.",
}


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "verify-negative")


@pytest.fixture(scope="module")
def outcomes(pristine: Project) -> Results[str, Outcome]:
    def run(name: str) -> Outcome:
        project = copy(pristine, f"{list(SCENARIOS).index(name):02d}")
        return Outcome(project, SCENARIOS[name](project))

    return parallel({name: (lambda name=name: run(name)) for name in SCENARIOS}, workers=4)


def document(outcomes: Results[str, Outcome], name: str) -> dict[str, Any]:
    found = outcomes[name]
    return evidence(found.project, found.done)


def skipped_after(data: dict[str, Any], failed: str) -> None:
    """Every selected step after a failing one of V1 to V5b is skipped, V6 and V7 too."""
    shown = statuses(data)
    later = SELECTED[SELECTED.index(failed) + 1 :]
    assert {step: shown[step] for step in later} == dict.fromkeys(later, "skipped")
    for step in later:
        assert steps(data)[step]["note"], f"{step} is skipped without saying why"


# --- Solved when: a missing column fails V6 with a hint -----------------------------------------


def test_a_missing_column_fails_v6_with_a_hint(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "missing column")
    assert outcomes["missing column"].done.code == 1
    assert steps(data)["V6"]["status"] == "fail"
    named = [f for f in findings(data, "V6", "V6/schema") if "order_count" in f["message"]]
    assert named, findings(data, "V6")
    assert all(f["severity"] == "error" for f in named)
    assert any(MART_SQL_NAME in f["hint"] and "add" in f["hint"].lower() for f in named), named


def test_a_missing_column_still_lets_v7_run(outcomes: Results[str, Outcome]) -> None:
    """V6 to V14 always run: a V6 failure does not skip V7."""
    data = document(outcomes, "missing column")
    assert steps(data)["V7"]["status"] != "skipped"
    assert {step: statuses(data)[step] for step in ("V1", "V2", "V3", "V4")} == dict.fromkeys(
        ("V1", "V2", "V3", "V4"), "pass"
    )


# --- Solved when: a failing quality rule fails V7 -----------------------------------------------


def test_a_failing_library_rule_fails_v7_and_names_the_rule(
    outcomes: Results[str, Outcome],
) -> None:
    data = document(outcomes, "library rule")
    assert outcomes["library rule"].done.code == 1
    assert steps(data)["V7"]["status"] == "fail"
    named = [
        f for f in findings(data, "V7", "V7/quality") if "mart_rev_region_valid" in f["message"]
    ]
    assert named, findings(data, "V7")
    assert named[0]["severity"] == "error"
    assert steps(data)["V6"]["status"] == "pass"


def test_a_failing_sql_rule_fails_v7_and_names_the_rule(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "sql rule")
    assert outcomes["sql rule"].done.code == 1
    assert steps(data)["V7"]["status"] == "fail"
    rule = FAILING_SQL_RULE["id"]
    assert [f for f in findings(data, "V7", "V7/quality") if rule in f["message"]], findings(
        data, "V7"
    )


def test_rules_that_hold_leave_no_finding(outcomes: Results[str, Outcome]) -> None:
    """Only the broken rule is reported: the rules of the contract that hold say nothing."""
    data = document(outcomes, "sql rule")
    messages = " ".join(f["message"] for f in findings(data, "V7"))
    for rule in ("mart_rev_rows", "mart_rev_grain", "mart_rev_region_valid"):
        assert rule not in messages


def test_a_failing_warning_rule_is_reported_and_does_not_fail_v7(
    outcomes: Results[str, Outcome],
) -> None:
    data = document(outcomes, "warning rule")
    assert outcomes["warning rule"].done.code == 0, outcomes["warning rule"].done.text
    assert steps(data)["V7"]["status"] == "pass"
    rule = WARNING_RULE["id"]
    named = [f for f in findings(data, "V7", "V7/quality") if rule in f["message"]]
    assert [f["severity"] for f in named] == ["warning"], findings(data, "V7")


# --- pack checks through `custom` quality rules -------------------------------------------------


def test_a_pack_check_that_holds_passes_v7(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "pack check passes")
    assert outcomes["pack check passes"].done.code == 0, outcomes["pack check passes"].done.text
    assert steps(data)["V7"]["status"] == "pass"
    assert findings(data, "V7", "V7/check") == []


def test_a_violated_pack_check_fails_v7(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "pack check fails")
    assert outcomes["pack check fails"].done.code == 1
    assert steps(data)["V7"]["status"] == "fail"
    found = findings(data, "V7", "V7/check")
    assert found, findings(data, "V7")
    text = " ".join(f"{f['message']} {f['hint']}" for f in found)
    assert PACK_CHECK["id"] in text or "non_negative" in text, found
    assert all(f["severity"] == "error" for f in found)
    assert steps(data)["V6"]["status"] == "pass", "a negative amount is not a schema problem"


# --- V1 to V5 fail fast -------------------------------------------------------------------------


def test_a_v1_failure_skips_every_later_step(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "standards")
    assert outcomes["standards"].done.code == 1
    assert steps(data)["V1"]["status"] == "fail"
    named = [f for f in findings(data, "V1", "NAM-001") if "OrderCount" in f["message"]]
    assert named, findings(data, "V1")
    skipped_after(data, "V1")
    assert all(statuses(data)[step] == "skipped" for step in LATER)


def test_a_function_outside_the_catalog_stops_before_ingestion(
    outcomes: Results[str, Outcome],
) -> None:
    """NEU-002 is a standards rule (V1) and the rule of `harness sql check` (V3).

    Whichever of the two reports it first, nothing from V4 on runs.
    """
    data = document(outcomes, "vendor function")
    assert outcomes["vendor function"].done.code == 1
    failed = [step for step in SELECTED if statuses(data)[step] == "fail"]
    assert failed[:1] in (["V1"], ["V3"]), statuses(data)
    named = [f for f in findings(data, failed[0], "NEU-002") if "isnull" in f["message"].lower()]
    assert named, findings(data, failed[0])
    skipped_after(data, failed[0])


# --- SEC-003: no secret reaches the evidence ----------------------------------------------------


def test_sec_003_no_secret_in_the_evidence_or_the_output(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["secret"]
    data = evidence(found.project, found.done)
    assert found.done.code == 0, found.done.text
    assert steps(data)["V4"]["status"] == "pass"
    assert WORD not in found.done.out
    assert WORD not in found.done.err
    assert WORD not in (found.project.root / EVIDENCE).read_text(encoding="utf-8")
    written = [p for p in sorted((found.project.root / FOLDER).rglob("*")) if p.is_file()]
    assert [p.name for p in written if WORD.encode() in p.read_bytes()] == []


def test_default_steps_run_v1_to_v7_and_name_the_owner_of_each_later_step(
    outcomes: Results[str, Outcome],
) -> None:
    """Without `--steps`, every step is listed; V8 to V14 belong to other problems."""
    found = outcomes["secret"]
    data = evidence(found.project, found.done)
    assert [step["id"] for step in data["steps"]] == list(CANONICAL)
    assert {step: statuses(data)[step] for step in SELECTED} == dict.fromkeys(SELECTED, "pass")
    for step, owner in OWNERS.items():
        assert steps(data)[step]["status"] == "skipped"
        assert owner in steps(data)[step]["note"], (step, steps(data)[step]["note"])


# --- review fixes (spec-guardian, 2026-12-22) ----------------------------------------------------


def test_an_unbuilt_mart_fails_v5_even_without_v6(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["missing column, build only"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert steps(data)["V5"]["status"] == "fail"
    named = [f for f in findings(data, "V5", "V5/build") if MART in f["message"]]
    assert named, findings(data, "V5")
    assert "V6" in named[0]["hint"]
    assert named[0]["location"].endswith(MART_SQL_NAME)
    assert statuses(data)["V5b"] != "pass" or findings(data, "V5b"), "V5b compared nothing silently"


def test_a_missing_column_fails_v5_and_v6(outcomes: Results[str, Outcome]) -> None:
    data = document(outcomes, "missing column")
    assert steps(data)["V5"]["status"] == "fail"
    assert steps(data)["V6"]["status"] == "fail"


@pytest.mark.parametrize(("name", "text"), [("unknown column", "region_codex"),
                                            ("failing cast", "")])  # fmt: skip
def test_sql_the_engine_refuses_is_a_v5_finding_not_exit_3(
    outcomes: Results[str, Outcome], name: str, text: str
) -> None:
    found = outcomes[name]
    assert found.done.code == 1, found.done.text
    data = evidence(found.project, found.done)
    assert data["status"] == "fail"
    assert steps(data)["V5"]["status"] == "fail"
    errors = findings(data, "V5", "V5/build")
    assert errors, findings(data, "V5")
    assert all(f["hint"] for f in errors)
    assert text in " ".join(f["message"] for f in errors)
    assert steps(data)["V6"]["status"] != "skipped", "V6 must run on what was built"


def test_a_text_rule_is_noted_and_not_measured(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["text rule"]
    assert found.done.code == 0, found.done.text
    data = evidence(found.project, found.done)
    assert steps(data)["V7"]["status"] == "pass"
    assert "mart_rev_text" in steps(data)["V7"]["note"]


def test_a_hidden_build_failure_fails_the_first_selected_step(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["hidden build"]
    assert found.done.code == 1, found.done.text
    data = evidence(found.project, found.done)
    assert steps(data)["V5"]["status"] == "skipped"
    assert steps(data)["V6"]["status"] == "fail"
    assert findings(data, "V6", "V5/build"), findings(data, "V6")
    assert findings(data, "V6", "V6/schema"), "V6 still lists the columns"
