"""Solved when: importing a binding from `harness.core` fails `lint-imports` (NEU-003).

Each test breaks a copy of the source tree and runs the project's own configuration on it.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

type Run = Callable[..., subprocess.CompletedProcess[str]]

# SPEC 4.2 names the first seven. The rest are import names of the platform SDKs.
TOOLS = (
    "airflow",
    "dagster",
    "dbt",
    "dlt",
    "duckdb",
    "metricflow",
    "sqlmesh",
    "adbc_driver_manager",
    "clickhouse_connect",
    "databricks",
    "google",
    "mcp",
    "mssql_python",
    "snowflake",
)


def lint(run_tool: Run, copy: Path) -> subprocess.CompletedProcess[str]:
    # PYTHONPATH goes before site-packages, so the copy wins over the installed package.
    # The failing tests below prove it: their injected module exists only in the copy.
    env = {"PYTHONPATH": str(copy / "src")}
    return run_tool("lint-imports", "--no-cache", cwd=copy, env=env)


def inject(copy: Path, package: str, source: str) -> str:
    """Add a module with the given source and return its dotted name."""
    path = copy / "src" / "harness" / package / "injected_by_test.py"
    path.write_text(source, encoding="utf-8")
    return f"harness.{package}.injected_by_test"


def assert_reported(result: subprocess.CompletedProcess[str], module: str, target: str) -> None:
    assert result.returncode == 1, result.stdout + result.stderr
    # The report has a line like "harness.core.x -> duckdb (l.1)".
    assert re.search(rf"{re.escape(module)} -> {re.escape(target)}\b", result.stdout), result.stdout


def test_unchanged_source_passes_lint_imports(run_tool: Run, source_copy: Path) -> None:
    result = lint(run_tool, source_copy)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("package", ["core", "interfaces"])
def test_importing_a_binding_fails_lint_imports(
    run_tool: Run, source_copy: Path, package: str
) -> None:
    target = "harness.bindings.transform.dbt"
    assert (source_copy / "src" / Path(*target.split("."))).exists()
    module = inject(source_copy, package, f"import {target}\n")
    assert_reported(lint(run_tool, source_copy), module, target)


@pytest.mark.parametrize("package", ["core", "interfaces"])
@pytest.mark.parametrize("target", ["harness.agent", "harness.cli", "harness.extractors.ssrs"])
def test_importing_an_outer_layer_fails_lint_imports(
    run_tool: Run, source_copy: Path, package: str, target: str
) -> None:
    module = inject(source_copy, package, f"import {target}\n")
    assert_reported(lint(run_tool, source_copy), module, target)


def test_interfaces_importing_core_fails_lint_imports(run_tool: Run, source_copy: Path) -> None:
    module = inject(source_copy, "interfaces", "import harness.core.registry\n")
    assert_reported(lint(run_tool, source_copy), module, "harness.core.registry")


@pytest.mark.parametrize("package", ["core", "interfaces"])
def test_importing_duckdb_fails_lint_imports(
    run_tool: Run, source_copy: Path, package: str
) -> None:
    module = inject(source_copy, package, "import duckdb\n")
    assert_reported(lint(run_tool, source_copy), module, "duckdb")


@pytest.mark.parametrize("package", ["core", "interfaces"])
def test_every_tool_package_is_forbidden(run_tool: Run, source_copy: Path, package: str) -> None:
    module = inject(source_copy, package, "".join(f"import {tool}\n" for tool in TOOLS))
    result = lint(run_tool, source_copy)
    for tool in TOOLS:
        assert_reported(result, module, tool)


def test_importing_a_tool_through_a_helper_module_fails_lint_imports(
    run_tool: Run, source_copy: Path
) -> None:
    helper = source_copy / "src" / "harness" / "helper_by_test.py"
    helper.write_text("import duckdb\n", encoding="utf-8")
    inject(source_copy, "core", "import harness.helper_by_test\n")
    assert_reported(lint(run_tool, source_copy), "harness.helper_by_test", "duckdb")


@pytest.mark.parametrize("package", ["core", "interfaces"])
def test_mypy_is_strict_on_core_and_interfaces(
    run_tool: Run, source_copy: Path, package: str
) -> None:
    # A bare `list` passes default mypy and fails strict mode.
    inject(source_copy, package, "def first(rows: list) -> None:\n    print(rows)\n")
    target = f"src/harness/{package}/injected_by_test.py"
    result = run_tool("mypy", "--cache-dir", str(source_copy / ".cache"), target, cwd=source_copy)
    assert result.returncode == 1, result.stdout + result.stderr
    assert re.search(r"injected_by_test\.py:1: error: .*\[type-arg\]", result.stdout)
