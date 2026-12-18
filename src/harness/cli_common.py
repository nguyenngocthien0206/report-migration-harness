"""Options and output helpers shared by the command modules of the CLI."""

from __future__ import annotations

import functools
import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Annotated

import typer

from harness.errors import HarnessError
from harness.interfaces import Finding

RootOption = Annotated[
    Path | None,
    typer.Option(help="Project folder. Default: the closest one with harness.yaml, or Git."),
]
JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON instead of text.")]


def print_json(data: object) -> None:
    """Print JSON with stable key order."""
    typer.echo(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False))


def print_findings(findings: Iterable[Finding]) -> None:
    """Print one finding per line, with its hint below."""
    for finding in findings:
        typer.echo(f"{finding.location}: {finding.severity} {finding.rule}: {finding.message}")
        if finding.hint:
            typer.echo(f"    {finding.hint}")


def handles_errors[**P](command: Callable[P, None]) -> Callable[P, None]:
    """Turn harness errors into a short message and the matching exit code."""

    @functools.wraps(command)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            command(*args, **kwargs)
        except HarnessError as error:
            if kwargs.get("json_output"):
                print_json({"error": {"message": str(error), "type": type(error).__name__}})
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(error.exit_code) from error

    return wrapper
