"""Acceptance of `harness lint` as a user runs it. Solved when: it passes on the example project."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from harness.core.layout import kind_of

type Run = Callable[..., subprocess.CompletedProcess[str]]
type Edit = Callable[[str, str, str], int]

MANIFEST = "migrations/RET-001-monthly-net-revenue/migration.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"
TRANSFORM = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
WAVE = "waves/wave-1.yaml"

# Every kind has an example.
KINDS = {
    "access_policy", "ai_usage_policy", "approval_matrix", "bundle", "canonical_sql",
    "change_policy", "classification_policy", "config", "conformed_dimensions", "contract",
    "control_figure", "delivery", "evidence", "function_overrides", "functions", "glossary",
    "ingest", "inventory", "legal_holds", "manifest",
    "metric", "metric_fixture", "monitor", "pack", "pack_check", "parity_profile", "pipeline",
    "plan", "platform_profile",
    "principals", "product", "purposes_policy", "recon", "refdata", "refdata_approval",
    "reference_contract", "report", "residency_policy",
    "resources", "retention_policy", "roles", "rules", "signoff", "standards", "transform",
    "typemap", "waivers",
    "wave", "workbook_bundle",
}  # fmt: skip


@pytest.fixture(autouse=True)
def no_agent_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lint must not need the variables that `harness.yaml` mentions."""
    monkeypatch.delenv("AGENT_CMD", raising=False)


def report(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode in {0, 1}, result.stderr
    payload: dict[str, Any] = json.loads(result.stdout)
    assert set(payload) == {"status", "root", "checked", "not_checked", "findings"}
    errors = [f for f in payload["findings"] if f["severity"] == "error"]
    assert payload["status"] == ("fail" if errors else "pass")
    assert result.returncode == (1 if errors else 0)
    for finding in payload["findings"]:
        assert set(finding) == {"rule", "severity", "message", "hint", "location"}
    return payload


def test_lint_passes_on_the_example_project(run_tool: Run, repo_root: Path, examples: Path) -> None:
    result = run_tool("harness", "lint", "tests/fixtures/examples", "--json", cwd=repo_root)
    payload = report(result)
    assert payload["findings"] == []
    assert result.returncode == 0
    assert Path(payload["root"]) == examples
    files = [p.relative_to(examples).as_posix() for p in examples.rglob("*") if p.is_file()]
    assert payload["checked"] == len([file for file in files if kind_of(file)])


def test_every_kind_has_an_example(examples: Path) -> None:
    files = [p.relative_to(examples).as_posix() for p in examples.rglob("*") if p.is_file()]
    assert {kind for file in files if (kind := kind_of(file))} == KINDS


def test_function_overrides_have_a_path() -> None:
    assert kind_of("platforms/databricks/functions.yaml") == "function_overrides"
    assert kind_of("platforms/_canonical/functions.yaml") == "functions"


def test_text_output_of_a_clean_project(run_tool: Run, examples: Path) -> None:
    result = run_tool("harness", "lint", str(examples))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


def test_text_output_shows_every_part_of_a_finding(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    line = edit(DELIVERY, "retention: delivery_short", "retention: delivery_shrt")
    result = run_tool("harness", "lint", str(project))
    assert result.returncode == 1
    for text in (f"{DELIVERY}:{line}", "V2/reference", "delivery_shrt", "delivery_short"):
        assert text in result.stdout
    assert "Traceback" not in result.stderr


def test_single_file_reports_only_itself(run_tool: Run, project: Path, edit: Edit) -> None:
    line = edit(DELIVERY, "report: rpt.retail.monthly", "report: rpt.retail.yearly")
    edit(WAVE, "[RET-001]", "[RET-009]")
    payload = report(run_tool("harness", "lint", str(project / DELIVERY), "--json"))
    assert payload["checked"] == 1
    assert Path(payload["root"]) == project
    # One finding: the other references of the file resolve against the whole project.
    assert [(f["rule"], f["location"]) for f in payload["findings"]] == [
        ("V2/reference", f"{DELIVERY}:{line}")
    ]


def test_unrelated_broken_file_does_not_fail_a_selection(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    edit(WAVE, "[RET-001]", "[RET-009]")
    (project / "deliveries" / "broken.delivery.yaml").write_text("id: [", encoding="utf-8")
    payload = report(run_tool("harness", "lint", str(project / TRANSFORM), "--json"))
    assert payload["status"] == "pass"
    assert report(run_tool("harness", "lint", str(project), "--json"))["status"] == "fail"


def test_folder_and_several_paths_select_their_files(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    edit(WAVE, "[RET-001]", "[RET-009]")
    edit(DELIVERY, "retention: delivery_short", "retention: delivery_shrt")
    edit(SQL, "from orders\n", "from ref('orders')\n")
    paths = [str(project / "transforms"), str(project / WAVE)]
    payload = report(run_tool("harness", "lint", *paths, "--json"))
    assert payload["checked"] == 5
    files = [f["location"].partition(":")[0] for f in payload["findings"]]
    assert files == [SQL, WAVE]


def test_findings_are_sorted_by_file_line_and_rule(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    edit(WAVE, "[RET-001]", "[RET-009]")
    late = edit(MANIFEST, "- rec.l4.retail.finance_close", "- rec.l4.retail.finance_cloze")
    early = edit(MANIFEST, "priority: high", "priority: someday")
    assert early < 10 < late  # sorted as numbers, not as text
    command = ("harness", "lint", str(project), "--json")
    first = run_tool(*command, env={"PYTHONHASHSEED": "1"})
    second = run_tool(*command, env={"PYTHONHASHSEED": "2"})
    assert first.stdout == second.stdout
    locations = [f["location"] for f in report(first)["findings"]]
    # Line 15 holds the approved `oracle_hash`: `reconciliations` is part of the oracle.
    assert early < 15 < late
    assert locations == [
        f"{MANIFEST}:{early}",
        f"{MANIFEST}:15",
        f"{MANIFEST}:{late}",
        f"{WAVE}:5",
    ]


# Reference contracts of packs are checked as ODCS v3.2.0 since `semantic-layer`.
REFERENCE = "packs/retail-ecommerce/reference-contracts/orders.odcs.yaml"


@pytest.mark.parametrize("file", ["packs/core/source-systems/pos.yaml", "ops/silences.yaml"])
def test_file_of_a_later_problem_is_listed_as_not_checked(
    run_tool: Run, project: Path, file: str
) -> None:
    (project / file).parent.mkdir(exist_ok=True)
    (project / file).write_text("terms: []\n", encoding="utf-8")
    payload = report(run_tool("harness", "lint", str(project), "--json"))
    assert payload["not_checked"] == [file]
    assert payload["status"] == "pass"


def test_a_pack_reference_contract_is_checked_as_odcs(run_tool: Run, project: Path) -> None:
    payload = report(run_tool("harness", "lint", str(project / REFERENCE), "--json"))
    assert payload["checked"] == 1
    assert payload["not_checked"] == []
    assert payload["status"] == "pass"


def test_a_pack_reference_contract_of_another_odcs_version_fails_lint(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    edit(REFERENCE, "apiVersion: v3.2.0", "apiVersion: v3.0.0")
    payload = report(run_tool("harness", "lint", str(project), "--json"))
    assert payload["status"] == "fail"
    assert [f for f in payload["findings"] if f["location"].startswith(REFERENCE)]


def test_a_pack_reference_contract_that_is_not_odcs_fails_lint(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    edit(REFERENCE, "kind: DataContract", "kind: Table")
    payload = report(run_tool("harness", "lint", str(project), "--json"))
    assert payload["status"] == "fail"
    assert [f for f in payload["findings"] if f["location"].startswith(REFERENCE)]


@pytest.mark.parametrize("folder", [".", "transforms/mart/retail"])
def test_root_is_the_nearest_folder_with_a_config(
    run_tool: Run, project: Path, folder: str
) -> None:
    payload = report(run_tool("harness", "lint", "--json", cwd=project / folder))
    assert Path(payload["root"]) == project
    assert payload["status"] == "pass"


def test_relative_path_is_read_from_the_current_folder(run_tool: Run, project: Path) -> None:
    result = run_tool("harness", "lint", "retail", "--json", cwd=project / "transforms" / "mart")
    assert report(result)["checked"] == 2


def test_root_option_wins_over_detection(
    run_tool: Run, project: Path, examples: Path, edit: Edit
) -> None:
    edit(WAVE, "[RET-001]", "[RET-009]")
    result = run_tool("harness", "lint", "--root", str(project), "--json", cwd=examples)
    payload = report(result)
    assert Path(payload["root"]) == project
    assert payload["status"] == "fail"


def test_git_root_is_used_without_a_config(run_tool: Run, project: Path) -> None:
    (project / "harness.yaml").unlink()
    subprocess.run(["git", "init", "--quiet", str(project)], check=True)
    payload = report(run_tool("harness", "lint", str(project / WAVE), "--json"))
    assert Path(payload["root"]) == project


def test_lint_works_from_another_folder(run_tool: Run, project: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    here = run_tool("harness", "lint", str(project), "--json")
    there = run_tool("harness", "lint", str(project), "--json", cwd=elsewhere)
    assert here.stdout == there.stdout
    assert report(there)["status"] == "pass"


def test_lint_changes_no_file(run_tool: Run, project: Path) -> None:
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    report(run_tool("harness", "lint", str(project), "--json"))
    assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("path", ["no_such_file.yaml", "README.md", "empty"])
@pytest.mark.parametrize("json_flag", [(), ("--json",)])
def test_path_without_an_artifact_is_a_usage_error(
    run_tool: Run, project: Path, path: str, json_flag: tuple[str, ...]
) -> None:
    (project / "empty").mkdir()
    result = run_tool("harness", "lint", str(project / path), *json_flag)
    assert result.returncode == 2
    assert path in result.stderr
    assert "Traceback" not in result.stderr


def test_missing_root_is_a_usage_error(run_tool: Run, tmp_path: Path) -> None:
    result = run_tool("harness", "lint", "--root", str(tmp_path / "nothing"))
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


def test_generated_schemas_are_up_to_date(run_tool: Run) -> None:
    result = run_tool("harness", "schemas", "write", "--check")
    assert result.returncode == 0, result.stdout + result.stderr
