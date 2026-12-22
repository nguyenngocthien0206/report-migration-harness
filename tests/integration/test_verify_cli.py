"""`harness verify` refuses wrong usage with exit 2, before it builds or writes anything (SPEC 11).

Runs on a copy of the example project: none of these commands may get as far as a build.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

type Run = Callable[..., subprocess.CompletedProcess[str]]

FOLDER = "migrations/RET-001-monthly-net-revenue"


def fingerprint(root: Path) -> dict[str, str]:
    """Hash of every file of a project, so that a test sees any write."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def refused(run_tool: Run, project: Path, *args: str) -> str:
    """Run verify with `--json`; expect exit 2, one error document, no trace, no write."""
    before = fingerprint(project)
    result = run_tool("harness", "verify", *args, "--root", str(project), "--json", cwd=project)
    text = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 2, f"exit {result.returncode}: {text}"
    assert "Traceback" not in text, text
    message: str = json.loads(result.stdout)["error"]["message"]
    assert message
    assert fingerprint(project) == before, "a refused verify changed files"
    assert not (project / ".local").exists()
    assert not (project / "build").exists()
    return message


def test_the_command_exists(run_tool: Run) -> None:
    result = run_tool("harness", "verify", "--help")
    assert result.returncode == 0, result.stderr
    for option in ("--steps", "--binding", "--platform", "--root", "--json"):
        assert option in result.stdout


def test_an_unknown_migration_is_a_usage_error(run_tool: Run, project: Path) -> None:
    message = refused(run_tool, project, "NOPE-999")
    assert "NOPE-999" in message


@pytest.mark.parametrize(
    "steps",
    ["V9-V2", "X1", "V15", "V1-", "V1-X3", "", "V3,,V6", "V5c"],
)
def test_a_bad_step_selection_is_a_usage_error(run_tool: Run, project: Path, steps: str) -> None:
    refused(run_tool, project, "RET-001", "--steps", steps)


def test_a_platform_other_than_the_reference_engine_points_to_platform_rendering(
    run_tool: Run, project: Path
) -> None:
    message = refused(run_tool, project, "RET-001", "--platform", "databricks")
    assert "platform-rendering" in message
    assert "databricks" in message


@pytest.mark.parametrize("binding", ["transform=nope", "transform", "nope=plain_sql"])
def test_an_unknown_binding_is_a_usage_error(run_tool: Run, project: Path, binding: str) -> None:
    refused(run_tool, project, "RET-001", "--binding", binding)


def test_a_refused_verify_leaves_the_old_evidence_alone(run_tool: Run, project: Path) -> None:
    summary = project / FOLDER / "evidence" / "summary.json"
    before = summary.read_bytes()
    refused(run_tool, project, "RET-001", "--steps", "V9-V2")
    assert summary.read_bytes() == before
