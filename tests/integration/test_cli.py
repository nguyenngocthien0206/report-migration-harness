"""Acceptance of `harness` as a user runs it: a real process, exit codes, JSON on stdout."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import pytest

import harness

type Run = Callable[..., subprocess.CompletedProcess[str]]

ROW_KEYS = {
    "layer",
    "name",
    "target_status",
    "implemented",
    "installed",
    "extra",
    "source_types",
}


def bindings(result: subprocess.CompletedProcess[str]) -> list[dict[str, Any]]:
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(payload) == {"bindings"}
    rows: list[dict[str, Any]] = payload["bindings"]
    return rows


def test_version_prints_the_distribution_version(run_tool: Run) -> None:
    result = run_tool("harness", "--version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == version("report-migration-harness") == harness.__version__


def test_bindings_list_json_has_the_agreed_shape(run_tool: Run) -> None:
    rows = bindings(run_tool("harness", "bindings", "list", "--json"))
    assert rows
    for row in rows:
        assert set(row) == ROW_KEYS
        assert row["target_status"] in {"full", "render_only", "stub"}
        assert row["implemented"] is False
        # A stub has not chosen its packages, so it must not claim to be installed.
        expected = type(None) if row["target_status"] == "stub" else bool
        assert isinstance(row["installed"], expected)
        assert row["extra"] is None or isinstance(row["extra"], str)
        assert isinstance(row["source_types"], list)
    assert len({(row["layer"], row["name"]) for row in rows}) == len(rows)


def test_bindings_list_json_is_identical_across_runs(run_tool: Run, tmp_path: Path) -> None:
    command = ("harness", "bindings", "list", "--json")
    first = run_tool(*command, env={"PYTHONHASHSEED": "1"})
    # Another folder: the result must not depend on where the command runs.
    second = run_tool(*command, env={"PYTHONHASHSEED": "2"}, cwd=tmp_path)
    assert first.stdout == second.stdout
    keys = [(row["layer"], row["name"]) for row in bindings(first)]
    assert keys == sorted(keys)


def test_bindings_list_filters_by_layer(run_tool: Run) -> None:
    every = bindings(run_tool("harness", "bindings", "list", "--json"))
    only = bindings(run_tool("harness", "bindings", "list", "--layer", "transform", "--json"))
    assert only == [row for row in every if row["layer"] == "transform"]
    assert [row["name"] for row in only] == ["dbt", "plain_sql", "sqlmesh"]


def test_bindings_list_covers_extractors(run_tool: Run) -> None:
    rows = bindings(run_tool("harness", "bindings", "list", "--layer", "extractors", "--json"))
    assert "sqlserver_object" in [row["name"] for row in rows]


def test_reserved_layer_is_known_and_empty(run_tool: Run) -> None:
    assert bindings(run_tool("harness", "bindings", "list", "--layer", "mdm", "--json")) == []


def test_bindings_list_text_shows_planned_status(run_tool: Run) -> None:
    result = run_tool("harness", "bindings", "list", "--layer", "ingestion")
    assert result.returncode == 0, result.stderr
    for text in ("ingestion", "sql_copy", "lakeflow_connect", "render_only", "stub"):
        assert text in result.stdout


@pytest.mark.parametrize("json_flag", [(), ("--json",)])
def test_unknown_layer_exits_2_and_names_the_layer(
    run_tool: Run, json_flag: tuple[str, ...]
) -> None:
    result = run_tool("harness", "bindings", "list", "--layer", "no_such_layer", *json_flag)
    assert result.returncode == 2
    assert "no_such_layer" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "args",
    [("no-such-command",), ("bindings", "list", "--no-such-option"), ("bindings", "no-such")],
)
def test_usage_errors_exit_2(run_tool: Run, args: tuple[str, ...]) -> None:
    result = run_tool("harness", *args)
    assert result.returncode == 2
    assert "Traceback" not in result.stderr


def test_doctor_json_reports_the_worst_check(run_tool: Run) -> None:
    result = run_tool("harness", "doctor", "--json")
    report = json.loads(result.stdout)
    assert set(report) == {"status", "checks"}
    assert report["checks"]
    for check in report["checks"]:
        assert set(check) == {"name", "status", "detail"}
        assert check["status"] in {"ok", "warn", "fail"}
        assert check["name"]
        assert check["detail"]
    names = [check["name"] for check in report["checks"]]
    assert len(set(names)) == len(names)

    severity = ["ok", "warn", "fail"]
    worst = max((check["status"] for check in report["checks"]), key=severity.index)
    assert report["status"] == worst
    assert (result.returncode == 0) is (worst != "fail")


def test_doctor_without_external_tools_warns_but_passes(run_tool: Run, tmp_path: Path) -> None:
    # An empty PATH hides docker, node and the rest: all optional, so not a failure.
    result = run_tool("harness", "doctor", "--json", env={"PATH": str(tmp_path)})
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "warn"


def test_doctor_text_lists_the_same_checks_as_json(run_tool: Run) -> None:
    text = run_tool("harness", "doctor")
    report = json.loads(run_tool("harness", "doctor", "--json").stdout)
    for check in report["checks"]:
        assert check["name"] in text.stdout


def test_discovery_does_not_import_any_tool() -> None:
    """SPEC 4.2: listing bindings must work, and stay cheap, without loading a tool."""
    code = (
        "import sys\n"
        "from harness.core.registry import discover_bindings, is_installed\n"
        "rows = [(b, is_installed(b)) for b in discover_bindings()]\n"
        "tops = {m.split('.')[0] for b, _ in rows for m in b.modules}\n"
        "assert tops, 'no binding declares a package'\n"
        "print(sorted(tops & {m for m in sys.modules if '.' not in m} - {'google'}))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"
