"""`harness standards check|list` as a user runs them (problem `standards`).

Solved when:
- `uv run harness standards check tests/fixtures/examples` passes;
- an expired waiver fails; layer attribution is shown;
- SPEC 24 criterion 6 passes.

Exit codes: 0 pass, 1 findings with errors, 2 configuration or usage. `--today` makes the waiver
and review dates deterministic; the example waiver expires on 2027-03-31.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from harness.cli import app
from standards_support import (
    LANDING,
    TARGET,
    WAIVERS,
    apply_patch,
    copy_examples,
    line_at,
    registered_plugins,
    rename,
    rule_entry,
    write_rules,
)

type RunTool = Callable[..., subprocess.CompletedProcess[str]]

TODAY = "2026-12-22"
CLEAN: dict[str, str | None] = {
    "HARNESS_AGENT": None,
    "CLAUDE_CODE_CHILD_SESSION": None,
    "HARNESS_MODE": None,
    "AGENT_CMD": None,
}
FINDING_KEYS = {"rule", "severity", "message", "hint", "location", "layer", "waived_by"}
LIST_KEYS = {"id", "title", "severity", "layer", "source", "checked_by"}
LEVELS = {"error": "error", "warning": "warning"}
ORDER_COUNT = "schema[0].properties[3]"
ORDER_DATE = "schema[0].properties[1]"  # of the landing contract, waived by WVR-0001


def invoke(*args: str, code: int | None = None) -> Any:
    result = CliRunner().invoke(app, list(args), env=CLEAN)
    crashed = result.exception is not None and not isinstance(result.exception, SystemExit)
    assert not crashed, f"{args} raised {result.exception!r}"
    if code is not None:
        assert result.exit_code == code, f"{args}: {result.exit_code}\n{result.stdout}"
    return result


def check_json(root: Path, *extra: str, code: int) -> dict[str, Any]:
    result = invoke("standards", "check", str(root), "--today", TODAY, "--json", *extra, code=code)
    payload: dict[str, Any] = json.loads(result.stdout)
    assert set(payload) == {"status", "root", "today", "findings"}
    for finding in payload["findings"]:
        assert set(finding) == FINDING_KEYS, sorted(finding)
    errors = [f for f in payload["findings"] if f["severity"] == "error" and not f["waived_by"]]
    assert payload["status"] == ("fail" if errors else "pass")
    return payload


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return copy_examples(tmp_path / "project")


# --- Solved when: `uv run harness standards check tests/fixtures/examples` passes -----------------


def test_check_passes_on_the_example_project(run_tool: RunTool, repo_root: Path) -> None:
    result = run_tool(
        "harness", "standards", "check", "tests/fixtures/examples", "--today", TODAY, cwd=repo_root
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_check_json_on_the_example_project(examples: Path) -> None:
    payload = check_json(examples, code=0)
    assert payload["status"] == "pass"
    assert payload["today"] == TODAY
    assert Path(payload["root"]).resolve() == examples.resolve()
    waived = [f for f in payload["findings"] if f["waived_by"]]
    assert {(f["rule"], f["location"], f["layer"], f["waived_by"]) for f in waived} == {
        ("NAM-003", line_at(examples, LANDING, ORDER_DATE), "org", "WVR-0001")
    }


def test_json_flag_equals_format_json(examples: Path) -> None:
    flag = invoke("standards", "check", str(examples), "--today", TODAY, "--json", code=0)
    option = invoke(
        "standards", "check", str(examples), "--today", TODAY, "--format", "json", code=0
    )
    assert json.loads(flag.stdout) == json.loads(option.stdout)


def test_root_option_equals_path_argument(examples: Path) -> None:
    by_path = invoke("standards", "check", str(examples), "--today", TODAY, "--json", code=0)
    by_root = invoke("standards", "check", "--root", str(examples), "--today", TODAY, "--json")
    assert by_root.exit_code == 0
    assert json.loads(by_root.stdout) == json.loads(by_path.stdout)


# --- SPEC 24 criterion 6 --------------------------------------------------------------------------


def test_injected_error_exits_1_with_id_and_layer(root: Path) -> None:
    apply_patch(root, [rename(TARGET, "schema[0].properties[3].name", "OrderCount")])
    payload = check_json(root, code=1)
    assert payload["status"] == "fail"
    found = [f for f in payload["findings"] if f["rule"] == "NAM-001"]
    assert [(f["location"], f["layer"], f["severity"]) for f in found] == [
        (line_at(root, TARGET, ORDER_COUNT), "org", "error")
    ]
    assert found[0]["hint"]


def test_injected_warning_keeps_exit_0(root: Path) -> None:
    # Landing contracts are no oracle: the only finding is the warning.
    apply_patch(root, [{"file": LANDING, "remove": "slaProperties"}])
    payload = check_json(root, code=0)
    assert payload["status"] == "pass"
    found = [f for f in payload["findings"] if f["rule"] == "CON-008"]
    assert [(f["location"].partition(":")[0], f["layer"], f["severity"]) for f in found] == [
        (LANDING, "core", "warning")
    ]


def test_text_output_shows_rule_location_and_layer(root: Path) -> None:
    apply_patch(root, [rename(TARGET, "schema[0].properties[3].name", "OrderCount")])
    result = invoke("standards", "check", str(root), "--today", TODAY, code=1)
    assert "NAM-001" in result.stdout
    assert line_at(root, TARGET, ORDER_COUNT) in result.stdout
    assert "org" in result.stdout


def test_expired_waiver_exits_1(examples: Path) -> None:
    result = invoke("standards", "check", str(examples), "--today", "2027-04-01", "--json", code=1)
    payload = json.loads(result.stdout)
    assert payload["status"] == "fail"
    assert payload["today"] == "2027-04-01"
    expired = [
        f
        for f in payload["findings"]
        if f["location"].partition(":")[0] == WAIVERS and f["severity"] == "error"
    ]
    assert any("WVR-0001" in f["message"] for f in expired), expired
    nam = [f for f in payload["findings"] if f["location"].startswith(LANDING)]
    assert [(f["rule"], f["location"], f["waived_by"]) for f in nam] == [
        ("NAM-003", line_at(examples, LANDING, ORDER_DATE), None)
    ]


def test_unknown_rule_without_plugin_exits_2(root: Path) -> None:
    write_rules(root, "custom", [rule_entry("ORG-001", "org", "error")])
    result = invoke("standards", "check", str(root), "--today", TODAY, "--json", code=2)
    assert "ORG-001" in result.stdout + result.stderr


@pytest.mark.parametrize(
    "extra", [("--today", "22/12/2026"), ("--format", "xml")], ids=["bad-date", "bad-format"]
)
def test_usage_errors_exit_2(examples: Path, extra: tuple[str, str]) -> None:
    invoke("standards", "check", str(examples), *extra, code=2)


# --- SARIF ----------------------------------------------------------------------------------------


def sarif(root: Path, output: Path, code: int) -> dict[str, Any]:
    invoke(
        "standards", "check", str(root), "--today", TODAY,
        "--format", "sarif", "--output", str(output), code=code,
    )  # fmt: skip
    document: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
    return document


def test_sarif_is_a_valid_2_1_0_log(root: Path, tmp_path: Path) -> None:
    PLUGINS = registered_plugins()

    apply_patch(root, [rename(TARGET, "schema[0].properties[3].name", "OrderCount")])
    apply_patch(root, [{"file": TARGET, "remove": "slaProperties"}])
    document = sarif(root, tmp_path / "out" / "standards.sarif", code=1)
    expected = check_json(root, code=1)["findings"]

    assert document["version"] == "2.1.0"
    assert len(document["runs"]) == 1
    run = document["runs"][0]
    driver = run["tool"]["driver"]
    assert driver["name"]
    rule_ids = [rule["id"] for rule in driver["rules"]]
    assert len(rule_ids) == len(set(rule_ids)), "each rule once"
    assert set(PLUGINS) <= set(rule_ids)
    results = run["results"]
    assert len(results) == len(expected)
    seen: set[tuple[str, str, int | None, str]] = set()
    for result in results:
        assert driver["rules"][result["ruleIndex"]]["id"] == result["ruleId"]
        assert result["level"] in {"error", "warning", "note"}
        assert result["message"]["text"]
        location = result["locations"][0]["physicalLocation"]
        uri = location["artifactLocation"]["uri"]
        assert not uri.startswith("/") and "://" not in uri and "\\" not in uri, uri
        assert not Path(uri).is_absolute()
        line = location.get("region", {}).get("startLine")
        if line is not None:
            assert isinstance(line, int) and line >= 1
        layer = result["properties"]["layer"]
        assert layer in {"core", "org"} or layer.startswith("pack:"), layer
        seen.add((result["ruleId"], uri, line, result["level"]))
    for finding in expected:
        file, _, line = finding["location"].rpartition(":")
        if not line.isdigit():
            file, line = finding["location"], ""
        # A waived finding may be a note: code scanning ignores `suppressions`.
        levels = {LEVELS[finding["severity"]], *(["note"] if finding["waived_by"] else [])}
        keys = {(finding["rule"], file, int(line) if line else None, level) for level in levels}
        assert keys & seen, f"{finding} not in SARIF results"
    nam = [r for r in results if r["ruleId"] == "NAM-001"]
    assert [r["properties"]["layer"] for r in nam] == ["org"]
    lines = [r["locations"][0]["physicalLocation"]["region"]["startLine"] for r in nam]
    assert [f"{TARGET}:{line}" for line in lines] == [line_at(root, TARGET, ORDER_COUNT)]


def test_sarif_marks_waived_findings_as_suppressed(examples: Path, tmp_path: Path) -> None:
    document = sarif(examples, tmp_path / "standards.sarif", code=0)
    results = document["runs"][0]["results"]
    waived = [r for r in results if r["ruleId"] == "NAM-003"]
    assert len(waived) == 1
    suppressions = waived[0]["suppressions"]
    assert suppressions and all(s["kind"] == "external" for s in suppressions)
    location = waived[0]["locations"][0]["physicalLocation"]
    uri = location["artifactLocation"]["uri"]
    # Relative to the project, or to the top of the repository that holds it.
    assert uri == LANDING or uri.endswith(f"/{LANDING}"), uri
    assert not Path(uri).is_absolute()
    assert f"{LANDING}:{location['region']['startLine']}" == line_at(examples, LANDING, ORDER_DATE)
    for result in results:
        if result is not waived[0]:
            assert not result.get("suppressions")


# --- standards list -------------------------------------------------------------------------------


def test_list_shows_every_catalog_rule_and_where_it_is_checked(examples: Path) -> None:
    from harness.core.standards.catalog import core_rules
    from harness.core.standards.registry import ELSEWHERE, OWNED_BY

    PLUGINS = registered_plugins()

    result = invoke("standards", "list", "--root", str(examples), "--json", code=0)
    payload = json.loads(result.stdout)
    assert set(payload) == {"rules"}
    rows = {row["id"]: row for row in payload["rules"]}
    for row in payload["rules"]:
        assert set(row) == LIST_KEYS, sorted(row)
    assert len(rows) == len(payload["rules"]), "each rule once"
    assert set(core_rules()) <= set(rows)
    assert len(core_rules()) == 71
    for rule_id in core_rules():
        if rule_id in PLUGINS:
            expected = "standards"
        elif rule_id in ELSEWHERE:
            expected = ELSEWHERE[rule_id]
        else:
            expected = f"problem:{OWNED_BY[rule_id]}"
        assert rows[rule_id]["checked_by"] == expected, rule_id
    assert rows["CON-012"]["checked_by"] == "harness guard"
    assert rows["SGN-002"]["checked_by"] == "harness signoff check"
    assert rows["PAR-004"]["checked_by"] == "standards"  # a plugin since the problem `parity`
    assert rows["NAM-001"]["layer"] == "org"
    assert rows["NAM-001"]["source"].replace("\\", "/").endswith("standards/rules/naming.yaml")
    assert rows["NAM-004"]["layer"] == "core"
    assert rows["GOV-003"]["severity"] == "warning"
    assert "NAM-002" not in rows


def test_a_folder_without_artifacts_is_checked_by_the_rules_that_read_it(root: Path) -> None:
    (root / "docs" / "en").mkdir(parents=True)
    (root / "docs" / "vi").mkdir(parents=True)
    (root / "docs" / "en" / "guide.md").write_text("# Guide\n", encoding="utf-8")
    payload = check_json(root / "docs", code=1)
    assert {f["rule"] for f in payload["findings"]} == {"DOC-002"}
    (root / "docs" / "vi" / "guide.md").write_text("# Hướng dẫn\n", encoding="utf-8")
    assert check_json(root / "docs", code=0)["findings"] == []


def test_a_path_that_does_not_exist_is_a_usage_error(root: Path) -> None:
    invoke("standards", "check", str(root / "nowhere"), "--today", TODAY, code=2)
