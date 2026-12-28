"""RET-001 verified end to end with each transform binding (`verify-pipeline`, first bullet).

Solved when: `harness verify RET-001 --steps V1-V7` is green with both bindings, and V5b shows
identical outputs. Also here: the sandbox of the migration (owner decision 1 of the plan), the
evidence that `implemented` needs, and `versions.bindings` of SPEC 5.10.

Since the problem `parity`, a run with every step also runs V9 on the mart of the selected
transform binding; it must pass with each of them.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from estate_project import Done, Project, Results, parallel
from verify_support import (
    DEV_LANDING,
    DEV_MART,
    DLT_LANDING,
    EVIDENCE,
    INGESTION_BINDINGS,
    LANDING,
    LANDING_COLUMNS,
    LATER,
    MART_SQL,
    MIGRATION,
    OWNERS,
    SANDBOX,
    SELECTED,
    TRANSFORM_BINDINGS,
    assert_parity_green,
    assert_v8_passed,
    columns,
    copy,
    dev_state,
    evidence,
    execute,
    mart_in,
    row_hashes,
    schemas,
    staging_in,
    statuses,
    steps,
    tables,
    verify,
    workspace,
)

from harness.core.lifecycle import blockers
from harness.core.oracle import find_migration
from harness.core.project import Artifact
from harness.core.project import Project as HarnessProject

MART_COLUMNS = ["report_month", "region", "net_revenue", "order_count"]


@dataclass(frozen=True, slots=True)
class Run:
    project: Project
    done: Done
    before: dict[str, list[str] | None]  # the `dev_` relations before verify
    schemas_before: set[str]


@dataclass(frozen=True, slots=True)
class Rerun:
    project: Project
    first: Done
    second: Done
    before: dict[str, list[str] | None]


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "verify-ret001")


def run_with(pristine: Project, binding: str, every_step: bool = False) -> Run:
    project = copy(pristine, f"verify-{binding}{'-all' if every_step else ''}")
    before, known = dev_state(project), schemas(project)
    args = [] if every_step else ["--steps", "V1-V7"]
    if binding != TRANSFORM_BINDINGS[0]:
        args += ["--binding", f"transform={binding}"]
    return Run(project, verify(project, *args), before, known)


def rerun(pristine: Project) -> Rerun:
    """Verify, leave a stray table in the sandbox, verify again."""
    project = copy(pristine, "verify-rerun")
    before = dev_state(project)
    first = verify(project, "--steps", "V1-V7")
    schema = f"{SANDBOX}plain_sql_marts"
    execute(
        project,
        f'create schema if not exists "{schema}"',
        f'create table "{schema}"."stray_left_over" as select 1 as id',
    )
    return Rerun(project, first, verify(project, "--steps", "V1-V7"), before)


@pytest.fixture(scope="module")
def runs(pristine: Project) -> Results[str, Any]:
    jobs: dict[str, Any] = {b: (lambda b=b: run_with(pristine, b)) for b in TRANSFORM_BINDINGS}
    jobs |= {f"all-{b}": (lambda b=b: run_with(pristine, b, True)) for b in TRANSFORM_BINDINGS}
    jobs["rerun"] = lambda: rerun(pristine)
    return parallel(jobs, workers=3)


def run_of(runs: Results[str, Any], binding: str) -> Run:
    found: Run = runs[binding]
    return found


# --- Solved when: green with both bindings, V5b identical ---------------------------------------


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_verify_ret001_v1_to_v7_is_green_with_both_bindings(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    data = evidence(found.project, found.done)
    assert found.done.code == 0, found.done.text
    assert data["status"] == "pass"
    shown = statuses(data)
    assert {step: shown[step] for step in SELECTED} == dict.fromkeys(SELECTED, "pass")
    for step in SELECTED:
        errors = [f for f in steps(data)[step]["findings"] if f["severity"] == "error"]
        assert errors == [], f"{step}: {errors}"


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_v5b_shows_identical_outputs(runs: Results[str, Any], binding: str) -> None:
    found = run_of(runs, binding)
    data = evidence(found.project, found.done)
    assert steps(data)["V5b"]["status"] == "pass"
    assert steps(data)["V5b"]["findings"] == []


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_both_bindings_built_the_same_rows_in_the_sandbox(
    runs: Results[str, Any], binding: str
) -> None:
    """Read from the file, not from the evidence: V5b must not pass on relations that differ."""
    found = run_of(runs, binding)
    found.done.ok()
    marts = {b: row_hashes(found.project, mart_in(b)) for b in TRANSFORM_BINDINGS}
    stagings = {b: row_hashes(found.project, staging_in(b)) for b in TRANSFORM_BINDINGS}
    for name in TRANSFORM_BINDINGS:
        assert marts[name], f"{mart_in(name)} is missing or empty"
        assert stagings[name], f"{staging_in(name)} is missing or empty"
        assert columns(found.project, mart_in(name)) == MART_COLUMNS
    assert marts["plain_sql"] == marts["dbt"]
    assert stagings["plain_sql"] == stagings["dbt"]


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_the_sandbox_mart_equals_the_mart_that_transform_build_made(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    found.done.ok()
    dev = row_hashes(found.project, DEV_MART)
    assert dev, "the workspace has no dev mart"
    assert row_hashes(found.project, mart_in(binding)) == dev


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_both_ingestion_bindings_landed_the_same_rows(
    runs: Results[str, Any], binding: str
) -> None:
    """The preferred binding lands without its name, the other one with it (V4)."""
    found = run_of(runs, binding)
    found.done.ok()
    preferred = row_hashes(found.project, LANDING, LANDING_COLUMNS)
    assert preferred, f"{LANDING} is missing or empty"
    assert preferred == row_hashes(found.project, DEV_LANDING, LANDING_COLUMNS)
    assert row_hashes(found.project, DLT_LANDING, LANDING_COLUMNS) == preferred


# --- V9 with each transform binding (problem `parity`) ------------------------------------------


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_v9_passes_with_each_transform_binding(runs: Results[str, Any], binding: str) -> None:
    """Default and `--binding transform=dbt`: V9 compares the oracle with that binding's mart."""
    found = run_of(runs, f"all-{binding}")
    data = evidence(found.project, found.done)
    assert found.done.code == 0, found.done.text
    shown = statuses(data)
    assert {step: shown[step] for step in (*SELECTED, "V9")} == dict.fromkeys(
        (*SELECTED, "V9"), "pass"
    )
    assert_parity_green(found.project, data)


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_steps_of_other_problems_stay_skipped_and_v13_and_v14_pass(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, f"all-{binding}")
    data = evidence(found.project, found.done)
    for step, owner in OWNERS.items():
        assert steps(data)[step]["status"] == "skipped", step
        assert owner in steps(data)[step]["note"], (step, steps(data)[step]["note"])
    # V13 runs since `reconciliation`, on the mart that this transform binding built.
    assert "V13" not in OWNERS
    assert steps(data)["V13"]["status"] == "pass", steps(data)["V13"]
    levels = {item["level"] for item in data["reconciliation"]["recons"]}
    assert {"L0", "L1"} <= levels
    # V14 runs since `report-layer`: the report against the marts and against the old workbook.
    assert "V14" not in OWNERS
    assert (steps(data)["V14"]["status"], steps(data)["V14"]["findings"]) == ("pass", [])
    assert_v8_passed(found.project.root, data)


# --- the evidence document ----------------------------------------------------------------------


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_summary_json_equals_the_json_output_and_validates(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    data = evidence(found.project, found.done)  # equality and both validations are in there
    assert (data["platform"], data["reference_engine"]) == ("duckdb", "duckdb")
    assert data["parity"] == {"cases": []}
    assert data["started_at"] <= data["finished_at"]


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_versions_list_both_transform_and_both_ingestion_bindings_with_tools(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    data = evidence(found.project, found.done)
    listed = {(item["layer"], item["name"]): item for item in data["versions"]["bindings"]}
    wanted = [("transform", name) for name in TRANSFORM_BINDINGS]
    wanted += [("ingestion", name) for name in INGESTION_BINDINGS]
    for key in wanted:
        assert key in listed, f"{key} is not in versions.bindings: {sorted(listed)}"
        assert listed[key]["tools"], f"{key} has no tool versions"
    assert "mart.retail.monthly_net_revenue" in data["versions"]["contracts"]
    assert {"core", "retail-ecommerce"} <= set(data["versions"]["packs"])
    assert "duckdb" in data["versions"]["platform_profiles"]


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_steps_that_were_not_selected_are_skipped_with_a_note(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    data = evidence(found.project, found.done)
    for step in LATER:
        assert steps(data)[step]["status"] == "skipped", step
        assert steps(data)[step]["note"], step


# --- the sandbox of the migration ---------------------------------------------------------------


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_verify_never_touches_the_dev_schemas(runs: Results[str, Any], binding: str) -> None:
    found = run_of(runs, binding)
    found.done.ok()
    assert found.before, "the workspace has no dev relations to protect"
    assert dev_state(found.project) == found.before


@pytest.mark.parametrize("binding", TRANSFORM_BINDINGS)
def test_verify_writes_only_schemas_of_its_own_sandbox(
    runs: Results[str, Any], binding: str
) -> None:
    found = run_of(runs, binding)
    found.done.ok()
    new = schemas(found.project) - found.schemas_before
    assert new, "verify created no sandbox schema"
    assert sorted(s for s in new if not s.startswith(SANDBOX)) == []
    expected = {
        f"{SANDBOX}landing_salesdb",
        f"{SANDBOX}dlt_landing_salesdb",
        *(f"{SANDBOX}{b}_{layer}" for b in TRANSFORM_BINDINGS for layer in ("staging", "marts")),
    }
    assert expected <= new, sorted(expected - new)


def test_a_second_verify_starts_from_an_empty_sandbox(runs: Results[str, Any]) -> None:
    found: Rerun = runs["rerun"]
    evidence(found.project, found.second)
    found.first.ok()
    found.second.ok()
    leftover = [name for name in tables(found.project, SANDBOX) if name.endswith("stray_left_over")]
    assert leftover == []
    assert dev_state(found.project) == found.before


# --- lifecycle: `implemented` needs evidence of the current inputs ------------------------------


def verify_reasons(root: Any) -> list[str]:
    """What keeps RET-001 out of `implemented` that is about verify and its evidence."""
    project = HarnessProject.load(root)
    manifest: Artifact = find_migration(project, MIGRATION)
    found = blockers(project, manifest, "implemented", gates=lambda *_: None)
    return [r for r in found if "verify" in r.lower() or "summary.json" in r]


def test_implemented_is_blocked_before_verify_ran(pristine: Project) -> None:
    assert not (pristine.root / EVIDENCE).exists()
    assert verify_reasons(pristine.root) != []


def test_implemented_opens_once_verify_wrote_evidence_of_the_current_inputs(
    runs: Results[str, Any],
) -> None:
    found = run_of(runs, TRANSFORM_BINDINGS[0])
    found.done.ok()
    assert verify_reasons(found.project.root) == []


def test_implemented_is_blocked_again_when_an_input_changed_after_verify(
    runs: Results[str, Any],
) -> None:
    found = run_of(runs, TRANSFORM_BINDINGS[0])
    found.done.ok()
    project = copy(found.project, "verify-stale")
    path = project.root / MART_SQL
    path.write_text(path.read_text(encoding="utf-8") + "-- changed after verify\n", "utf-8")
    assert verify_reasons(project.root) != []


def test_implemented_is_blocked_again_without_summary_json(runs: Results[str, Any]) -> None:
    found = run_of(runs, TRANSFORM_BINDINGS[0])
    found.done.ok()
    project = copy(found.project, "verify-no-evidence")
    (project.root / EVIDENCE).unlink()
    assert verify_reasons(project.root) != []
