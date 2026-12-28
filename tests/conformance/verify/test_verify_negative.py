"""Verify fails where it must (second "Solved when" of `verify-pipeline`), and keeps secrets.

Solved when: a missing column fails V6 with a hint; a failing quality rule fails V7. Also here:
pack checks as `custom` quality rules, rule severity, fail-fast of V1 to V5, and SEC-003.
Every scenario runs on its own copy of one workspace, side by side.

Since the problem `parity`: a parity failure fails V9 with exit 1, an invalid accepted difference
fails V9, a parity spec naming a column the oracle lacks is a usage error (exit 2), a V5 failure
blocks V9 (also when only V9 is selected), a manifest without `parity` skips V9, `parity.md` and
the diff CSVs mask classified values, and a target that differs from the workbook snapshot only
warns unless the snapshot is gating (SPEC 6.6, Q-087).
"""

from __future__ import annotations

import csv
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from verify_support import (
    CANONICAL,
    EVIDENCE,
    EVIDENCE_DIR,
    FAILING_SQL_RULE,
    FOLDER,
    LATER,
    MANIFEST,
    MART,
    MART_SQL,
    MART_SQL_NAME,
    OWNERS,
    PACK_CHECK,
    PARITY_CASES,
    PARITY_MODES,
    SELECTED,
    WARNING_RULE,
    add_rule,
    assert_parity_green,
    assert_v8_passed,
    copy,
    diff_file,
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


NO_VAT = ("round(sum(gross_amount / 1.1), 0)", "round(sum(gross_amount), 0)")
# 2026-02 of the RET-001 oracle after `round(NetRevenueRaw, 0)` (tests/golden/legacy/RET-001), and
# the same months without VAT removed: values that a masked report must not show.
NET_REVENUE_VALUES = ("120450000", "512800000", "301250000", "132495000", "564080000", "331375000")


def parity_failure(project: Project) -> Done:
    """VAT is no longer removed: V1 to V7 hold, the oracle does not."""
    replace_in(project, MART_SQL, *NO_VAT)
    return verify(project)


def invalid_accepted_difference(project: Project) -> Done:
    """An accepted difference for a key and measure that match exactly: it covers nothing."""

    def change(manifest: Any) -> None:
        manifest["accepted_differences"] = [
            {
                "case": "feb_boundary",
                "key": {"ReportMonth": "2026-02", "Region": "HN"},
                "measure": "NetRevenueRaw",
                "expected": {"legacy": 301250000, "target": 301250001},
                "reason": "Synthetic: a stale acceptance that no difference matches.",
                "approved_by": "retail-owner@example.com",
                "approved_on": "2026-12-23",
            }
        ]

    project.edit(MANIFEST, change)
    return verify(project)


def unknown_parity_measure(project: Project) -> Done:
    """The parity spec names a measure that the oracle result set does not have.

    The right one stays: without it PRS-001 stops the run at V1, because nobody compares its column.
    """

    def change(manifest: Any) -> None:
        measures = manifest["parity"]["measures"]
        measures["GrossRevenueX"] = dict(measures["NetRevenueRaw"])

    project.edit(MANIFEST, change)
    return verify(project)


def missing_column_all_steps(project: Project) -> Done:
    """V5 fails on the mart: V9 has nothing to compare."""
    replace_in(
        project, MART_SQL, f"{NET_REVENUE},\n    count(*) as order_count\n", f"{NET_REVENUE}\n"
    )
    return verify(project)


def masked(project: Project) -> Done:
    """Net revenue becomes confidential (masking `hash`), and parity fails on it."""
    edit_contract(
        project,
        lambda data: mart_property(data, "net_revenue").update(classification="confidential"),
    )
    replace_in(project, MART_SQL, *NO_VAT)
    return verify(project)


def build_failure_v9_only(project: Project) -> Done:
    """Only V9 is selected; the mart does not build. V4 and V5 run for V9 and hand it their
    failure (before the fix, V9 was skipped and the run exited 0)."""
    replace_in(project, MART_SQL, "    region_code as region,", "    no_such_column as region,")
    return verify(project, "--steps", "V9")


def no_parity_block(project: Project) -> Done:
    """A migration before `specified` may have no parity block yet."""

    def change(manifest: Any) -> None:
        del manifest["parity"]

    project.edit(MANIFEST, change)
    return verify(project)


# One fulfilled order of HN on 2026-02-01 (demo estate): +110000 VND gross, +100000 net. The
# source and the emulated oracle move together; the pasted workbook snapshot does not.
CHANGED_ORDER = "update dbo.SalesOrder set AmountVND = AmountVND + 110000 where OrderID = 369"


def workbook_differs(project: Project, gating: bool) -> Done:
    project.sql(CHANGED_ORDER)
    if gating:

        def change(manifest: Any) -> None:
            manifest["legacy"]["oracle"]["workbook_snapshot"]["gating"] = True

        project.edit(MANIFEST, change)
    return verify(project)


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
    "parity failure": parity_failure,
    "invalid accepted difference": invalid_accepted_difference,
    "unknown parity measure": unknown_parity_measure,
    "missing column, all steps": missing_column_all_steps,
    "masked": masked,
    "build failure, V9 only": build_failure_v9_only,
    "no parity block": no_parity_block,
    "workbook differs": lambda project: workbook_differs(project, gating=False),
    "workbook differs, gating": lambda project: workbook_differs(project, gating=True),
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


def test_default_steps_run_v1_to_v9_and_v13_and_name_the_owner_of_each_later_step(
    outcomes: Results[str, Outcome],
) -> None:
    """Without `--steps`, every step is listed; V8, V9 and V13 run and pass, V10 to V12 and V14
    belong to other problems.

    Changed on purpose by the problem `parity`: V9 was skipped with a note naming `parity`; by
    `semantic-layer`: V8 was skipped with a note naming `semantic-layer`; by `reconciliation`: V13
    was skipped with a note naming `reconciliation`; by `industry-packs`: V8 was skipped because
    no mart column of the root named a metric; and by `report-layer`: V14 was skipped with a note
    naming `report-layer`.
    """
    found = outcomes["secret"]
    data = evidence(found.project, found.done)
    assert [step["id"] for step in data["steps"]] == list(CANONICAL)
    assert {step: statuses(data)[step] for step in SELECTED} == dict.fromkeys(SELECTED, "pass")
    assert_parity_green(found.project, data)
    assert "V9" not in OWNERS
    assert "V8" not in OWNERS
    assert "V13" not in OWNERS
    assert steps(data)["V13"]["status"] == "pass", steps(data)["V13"]
    assert "V14" not in OWNERS
    assert steps(data)["V14"]["status"] == "pass", steps(data)["V14"]
    for step, owner in OWNERS.items():
        assert steps(data)[step]["status"] == "skipped"
        assert owner in steps(data)[step]["note"], (step, steps(data)[step]["note"])
    assert_v8_passed(found.project.root, data)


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


# --- parity (problem `parity`) ------------------------------------------------------------------


def test_a_parity_failure_fails_v9_with_exit_1_and_a_hint(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["parity failure"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert {step: statuses(data)[step] for step in SELECTED} == dict.fromkeys(SELECTED, "pass")
    assert steps(data)["V9"]["status"] == "fail"
    named = findings(data, "V9", "V9/units_currency")
    errors = [f for f in named if f["severity"] == "error"]
    assert errors, findings(data, "V9")
    assert all(f["hint"] for f in named)
    # The same mistake against the non-gating workbook snapshot only warns (SPEC 6.6, Q-087).
    for item in named:
        snapshot = item["message"].startswith("Against the workbook snapshot: ")
        assert item["severity"] == ("warning" if snapshot else "error"), item
    cases = {(c["name"], c["oracle_mode"]): c for c in data["parity"]["cases"]}
    assert set(cases) == {(name, mode) for name in PARITY_CASES for mode in PARITY_MODES}
    assert all(case["measure_failures"] > 0 for case in cases.values()), cases
    for name in PARITY_CASES:
        rows = diff_rows(found.project, name)
        assert rows, f"diffs/{name}.csv lists no difference"
        assert {row["status"] for row in rows} == {"measure_mismatch"}, rows


def test_an_invalid_accepted_difference_fails_v9(outcomes: Results[str, Outcome]) -> None:
    """Solved when: "An invalid accepted difference fails"."""
    found = outcomes["invalid accepted difference"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert steps(data)["V9"]["status"] == "fail"
    named = findings(data, "V9", "V9/accepted")
    assert named, findings(data, "V9")
    assert all(f["severity"] == "error" for f in named)
    errors = [f for f in findings(data, "V9") if f["severity"] == "error"]
    assert {f["rule"] for f in errors} == {"V9/accepted"}, errors


def test_a_parity_spec_naming_a_column_the_oracle_lacks_exits_2(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["unknown parity measure"]
    assert found.done.code == 2, found.done.text
    assert "Traceback" not in found.done.text
    assert "GrossRevenueX" in found.done.text


def test_a_v5_failure_blocks_v9_and_v13(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["missing column, all steps"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert steps(data)["V5"]["status"] == "fail"
    assert steps(data)["V9"]["status"] == "skipped"
    assert steps(data)["V9"]["note"], "V9 says why it did not run"
    assert findings(data, "V9") == []
    assert data["parity"]["cases"] == []
    # V13 reads the build too (`reconciliation`): it compares nothing half built.
    assert steps(data)["V13"]["status"] == "skipped"
    assert steps(data)["V13"]["note"], "V13 says why it did not run"
    assert findings(data, "V13") == []
    assert (data.get("reconciliation") or {"recons": []})["recons"] == []


def test_parity_reports_mask_classified_values(outcomes: Results[str, Outcome]) -> None:
    """`confidential` has masking `hash` in governance/policies/classification.yaml."""
    found = outcomes["masked"]
    data = evidence(found.project, found.done)
    assert steps(data)["V9"]["status"] == "fail", steps(data)["V9"]
    folder = found.project.root / EVIDENCE_DIR
    reports = {"parity.md": (folder / "parity.md").read_text(encoding="utf-8")}
    for name in PARITY_CASES:
        reports[f"{name}.csv"] = (folder / "diffs" / f"{name}.csv").read_text(encoding="utf-8")
    for name, text in reports.items():
        plain = "".join(ch for ch in text if ch not in ", _.\u00a0\u202f")
        shown = [value for value in NET_REVENUE_VALUES if value in plain]
        assert shown == [], f"{name} shows confidential values {shown}"
    for name in PARITY_CASES:
        rows = diff_rows(found.project, name)
        assert rows, name
        for row in rows:
            masked_cells = [key for key, value in row.items() if value == "***"]
            assert masked_cells, f"{name}.csv: nothing written as *** in {row}"
            assert "HN" in row.values() or "HCM" in row.values() or "DN" in row.values(), row


def diff_rows(project: Project, case: str, file: str | None = None) -> list[dict[str, str]]:
    path = project.root / EVIDENCE_DIR / "diffs" / (file or f"{case}.csv")
    assert path.is_file(), f"{path} was not written"
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_a_build_failure_reaches_v9_when_only_v9_is_selected(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["build failure, V9 only"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert steps(data)["V9"]["status"] == "fail"
    assert findings(data, "V9", "V5/build"), findings(data, "V9")
    for step in ("V5", "V6", "V7"):
        assert steps(data)[step]["status"] == "skipped", step


def test_a_manifest_without_parity_skips_v9_and_names_specified(
    outcomes: Results[str, Outcome],
) -> None:
    found = outcomes["no parity block"]
    data = evidence(found.project, found.done)
    assert found.done.code == 0, found.done.text
    assert steps(data)["V9"]["status"] == "skipped"
    assert "specified" in steps(data)["V9"]["note"]
    assert data["parity"]["cases"] == []


def workbook_entry(data: dict[str, Any], name: str) -> dict[str, Any]:
    (entry,) = [
        case
        for case in data["parity"]["cases"]
        if case["name"] == name and case["oracle_mode"] == "workbook_snapshot"
    ]
    return entry


def test_a_target_that_differs_from_the_workbook_only_warns(
    outcomes: Results[str, Outcome],
) -> None:
    """V9 warns, because its oracle is the legacy object.

    Changed on purpose by `report-layer`: the run was green. The new report shows another number
    than the workbook too, and that is an error of V14 since the owner's decision of 2026-12-27.
    """
    found = outcomes["workbook differs"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert [name for name, status in statuses(data).items() if status == "fail"] == ["V14"]
    assert {f["rule"] for f in findings(data, "V14")} == {"V14/workbook"}
    assert steps(data)["V9"]["status"] == "pass"
    oracle = {c["name"]: c for c in data["parity"]["cases"] if c["oracle_mode"] == "emulated"}
    assert all(case["measure_failures"] == 0 for case in oracle.values()), oracle
    for name in PARITY_CASES:
        assert workbook_entry(data, name)["measure_failures"] == 1, name
    warned = [f for f in findings(data, "V9") if f["severity"] == "warning"]
    assert warned, findings(data, "V9")
    assert all(f["message"].startswith("Against the workbook snapshot: ") for f in warned)
    assert [f for f in findings(data, "V9") if f["severity"] == "error"] == []
    text = (found.project.root / EVIDENCE_DIR / "parity.md").read_text(encoding="utf-8")
    for name in PARITY_CASES:
        assert f"Case `{name}` against the workbook snapshot: differs, not gating" in text
        rows = diff_rows(found.project, name, diff_file(name, "workbook_snapshot"))
        assert [(row["region"], row["status"]) for row in rows] == [("HN", "measure_mismatch")]
        assert diff_rows(found.project, name) == []


def test_a_gating_workbook_snapshot_fails_v9(outcomes: Results[str, Outcome]) -> None:
    found = outcomes["workbook differs, gating"]
    data = evidence(found.project, found.done)
    assert found.done.code == 1, found.done.text
    assert steps(data)["V9"]["status"] == "fail"
    errors = [f for f in findings(data, "V9") if f["severity"] == "error"]
    assert errors, findings(data, "V9")
    assert all(f["message"].startswith("Against the workbook snapshot: ") for f in errors)
    text = (found.project.root / EVIDENCE_DIR / "parity.md").read_text(encoding="utf-8")
    assert "Case `feb_boundary` against the workbook snapshot: fail" in text
