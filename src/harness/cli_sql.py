"""`harness sql`: check canonical SQL (NEU-002) and render it for one platform (SPEC 7)."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_findings, print_json
from harness.core.project import Project, find_root
from harness.core.sql import check_file, render_file
from harness.errors import CheckFailedError, ConfigError

sql_app = typer.Typer(no_args_is_help=True, help="Check and render canonical SQL.")

FileArgument = Annotated[Path, typer.Argument(help="Canonical SQL file of a transform.")]


def _locate(file: Path, root: Path | None) -> tuple[Project, str]:
    """Return the project and the path of the file inside it."""
    if not file.is_file():
        raise ConfigError(f"{file} does not exist.")
    folder = Path(os.path.realpath(root or find_root(file.parent)))
    real = Path(os.path.realpath(file))
    if not real.is_relative_to(folder):
        raise ConfigError(f"{file} is outside the project {folder}.")
    return Project.load(folder), real.relative_to(folder).as_posix()


@sql_app.command("check")
@handles_errors
def check(file: FileArgument, root: RootOption = None, json_output: JsonOption = False) -> None:
    """Check one canonical SQL file against its transform spec and the function catalog."""
    project, path = _locate(file, root)
    findings = check_file(project, path)
    status = "fail" if findings else "pass"
    if json_output:
        print_json(
            {"status": status, "file": path, "findings": [asdict(item) for item in findings]}
        )
    else:
        print_findings(findings)
        typer.echo(f"{path}: {status}, {len(findings)} findings.")
    if findings:
        raise typer.Exit(CheckFailedError.exit_code)


@sql_app.command("render")
@handles_errors
def render(
    file: FileArgument,
    platform: Annotated[str, typer.Option(help="Platform of `platforms/`, such as databricks.")],
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Print the SQL of one platform. A file that fails the check is not rendered."""
    project, path = _locate(file, root)
    sql = render_file(project, path, platform)
    if json_output:
        print_json({"file": path, "platform": platform, "sql": sql})
    else:
        typer.echo(sql)
