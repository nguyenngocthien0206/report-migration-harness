"""Options and output helpers shared by the command modules of the CLI.

An engine quotes the value that breaks a query. Agents run these commands too, so no value of an
engine message is printed (SPEC 26.3).
"""

from __future__ import annotations

import functools
import json
import os
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Annotated

import typer

from harness.core.agent.engine import without_values
from harness.errors import ConfigError, HarnessError
from harness.interfaces import Finding

RootOption = Annotated[
    Path | None,
    typer.Option(help="Project folder. Default: the closest one with harness.yaml, or Git."),
]
# Set for commands that an agent runs. `CLAUDECODE` is also set in the terminal of an IDE.
AGENT_VARIABLES = ("HARNESS_AGENT", "CLAUDE_CODE_CHILD_SESSION")
JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON instead of text.")]


def print_json(data: object) -> None:
    """Print JSON with stable key order."""
    data = without_values(data)
    typer.echo(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False))


def print_findings(findings: Iterable[Finding]) -> None:
    """Print one finding per line, with its hint below."""
    for finding in findings:
        message = without_values(finding.message)
        typer.echo(f"{finding.location}: {finding.severity} {finding.rule}: {message}")
        if finding.hint:
            typer.echo(f"    {finding.hint}")


def handles_errors[**P](command: Callable[P, None]) -> Callable[P, None]:
    """Turn harness errors into a short message and the matching exit code."""

    @functools.wraps(command)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            command(*args, **kwargs)
        except HarnessError as error:
            message = without_values(str(error))
            if kwargs.get("json_output"):
                print_json({"error": {"message": message, "type": type(error).__name__}})
            typer.echo(f"Error: {message}", err=True)
            raise typer.Exit(error.exit_code) from error

    return wrapper


def caller(root: Path, by: str | None) -> str:
    """Return who runs the command. Defense in depth: `signoff` adds a real identity."""
    in_agent = any(os.environ.get(name) for name in AGENT_VARIABLES)
    if in_agent and not (by or "").startswith("agent:"):
        return f"agent:{by}" if by else "agent:unknown"
    if by:
        return by
    result = subprocess.run(
        ["git", "config", "user.email"],  # noqa: S607 - the Git the user runs
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if not result.stdout.strip():
        raise ConfigError("Git has no user.email. Say who you are with --by.")
    return result.stdout.strip()
