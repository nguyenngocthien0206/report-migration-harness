"""Checks of the local environment for `harness doctor`."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass
from typing import Literal

from harness.core.registry import discover_bindings, is_installed
from harness.errors import ConfigError

type CheckStatus = Literal["ok", "warn", "fail"]

REQUIRED_PYTHON = (3, 12)

# Tools outside Python: name -> why it is useful. None of them is needed to run the CLI.
OPTIONAL_TOOLS: tuple[tuple[str, str], ...] = (
    ("docker", "runs the demo SQL Server; without it the demo uses emulated oracles"),
    ("git", "needed for evidence, guard and sign-off"),
    ("node", "builds Evidence reports"),
    ("soffice", "converts legacy .xls workbooks"),
    ("uv", "installs binding extras"),
)


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    """One line of the doctor report."""

    name: str
    status: CheckStatus
    detail: str


def check_python(version: tuple[int, int]) -> DoctorCheck:
    """Check the Python version against the one the project supports."""
    found = ".".join(map(str, version))
    if version == REQUIRED_PYTHON:
        return DoctorCheck("python", "ok", found)
    wanted = ".".join(map(str, REQUIRED_PYTHON))
    return DoctorCheck("python", "fail", f"found {found}, need {wanted}")


def check_tool(name: str, purpose: str) -> DoctorCheck:
    """Check that an optional command is on PATH."""
    if shutil.which(name):
        return DoctorCheck(name, "ok", "found")
    return DoctorCheck(name, "warn", f"not found; {purpose}")


def check_bindings() -> DoctorCheck:
    """Check that every registered binding loads."""
    try:
        bindings = discover_bindings()
    except ConfigError as error:
        return DoctorCheck("bindings", "fail", str(error))
    if not bindings:
        return DoctorCheck("bindings", "fail", "none registered; reinstall with: uv sync")
    usable = [info for info in bindings if info.target_status != "stub"]
    installed = sum(is_installed(info) for info in usable)
    implemented = sum(info.implemented for info in bindings)
    return DoctorCheck(
        "bindings",
        "ok",
        f"{len(bindings)} registered, {implemented} implemented, "
        f"packages available for {installed} of {len(usable)} that are not stubs",
    )


def run_checks() -> list[DoctorCheck]:
    """Run every check in a stable order."""
    version = (sys.version_info.major, sys.version_info.minor)
    tools = [check_tool(name, purpose) for name, purpose in OPTIONAL_TOOLS]
    return [check_python(version), check_bindings(), *tools]


def overall_status(checks: list[DoctorCheck]) -> CheckStatus:
    """Return the worst status."""
    statuses = {check.status for check in checks}
    if "fail" in statuses:
        return "fail"
    return "warn" if "warn" in statuses else "ok"
