"""Command line interface of the harness.

Exit codes: 0 pass, 1 check failed, 2 config or usage, 3 infrastructure.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table

from harness import __version__
from harness.core.doctor import overall_status, run_checks
from harness.core.lint import lint as run_lint
from harness.core.project import find_root
from harness.core.registry import discover_bindings, is_installed
from harness.core.schemas import outdated_schemas, write_schemas
from harness.errors import CheckFailedError, ConfigError, HarnessError, InfrastructureError

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__)
bindings_app = typer.Typer(no_args_is_help=True, help="Inspect registered bindings.")
app.add_typer(bindings_app, name="bindings")
schemas_app = typer.Typer(no_args_is_help=True, help="Manage generated JSON Schemas.")
app.add_typer(schemas_app, name="schemas")

JsonOption = Annotated[bool, typer.Option("--json", help="Print JSON instead of text.")]


def print_json(data: object) -> None:
    """Print JSON with stable key order."""
    typer.echo(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False))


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


def show_version(value: bool) -> None:
    """Print the version and stop."""
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=show_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Tool-neutral harness for migrating legacy reports with verifiable evidence."""


@app.command()
@handles_errors
def doctor(json_output: JsonOption = False) -> None:
    """Check the local environment. Missing optional tools are warnings; a failure exits 3."""
    checks = run_checks()
    status = overall_status(checks)
    if json_output:
        print_json({"status": status, "checks": [asdict(check) for check in checks]})
    else:
        for check in checks:
            typer.echo(f"{check.status:<5} {check.name}: {check.detail}")
    if status == "fail":
        # The report above already says what failed, so --json stays one document.
        raise typer.Exit(InfrastructureError.exit_code)


@bindings_app.command("list")
@handles_errors
def list_bindings(
    layer: Annotated[str | None, typer.Option(help="Show one layer only.")] = None,
    json_output: JsonOption = False,
) -> None:
    """List registered bindings. The status is the planned one; see 'implemented' for today."""
    rows: list[dict[str, Any]] = [
        {
            "layer": info.layer,
            "name": info.name,
            "target_status": info.target_status,
            "implemented": info.implemented,
            # Null when no package is declared: built in, or not decided yet.
            "installed": is_installed(info) if info.modules else None,
            "extra": info.extra,
            "source_types": list(info.source_types),
        }
        for info in discover_bindings(layer)
    ]
    if json_output:
        print_json({"bindings": rows})
        return
    table = Table("Layer", "Binding", "Target status", "Implemented", "Installed", "Extra")
    for row in rows:
        table.add_row(
            row["layer"],
            row["name"],
            row["target_status"],
            "yes" if row["implemented"] else "no",
            {True: "yes", False: "no", None: "-"}[row["installed"]],
            row["extra"] or "-",
        )
    Console().print(table)


@app.command()
@handles_errors
def lint(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Files or folders to report on. Default: the whole project."),
    ] = None,
    root: Annotated[
        Path | None,
        typer.Option(help="Project folder. Default: the closest one with harness.yaml, or Git."),
    ] = None,
    json_output: JsonOption = False,
) -> None:
    """Check neutral artifacts: schemas, places, references and tool syntax (V2, NEU-001)."""
    chosen = paths or []
    for path in chosen:
        if not path.exists():
            raise ConfigError(f"{path} does not exist.")
    report = run_lint(root or find_root(chosen[0] if chosen else Path.cwd()), chosen)
    if json_output:
        print_json(
            {
                "status": "pass" if report.passed else "fail",
                "root": str(report.root),
                "checked": len(report.checked),
                "not_checked": list(report.not_checked),
                "findings": [asdict(finding) for finding in report.findings],
            }
        )
    else:
        for finding in report.findings:
            typer.echo(f"{finding.location}: {finding.severity} {finding.rule}: {finding.message}")
            if finding.hint:
                typer.echo(f"    {finding.hint}")
        typer.echo(f"{len(report.checked)} files checked, {len(report.findings)} findings.")
    if not report.passed:
        raise typer.Exit(CheckFailedError.exit_code)


@schemas_app.command("write")
@handles_errors
def write_json_schemas(
    check: Annotated[
        bool, typer.Option("--check", help="Write nothing; fail when outdated.")
    ] = False,
    json_output: JsonOption = False,
) -> None:
    """Write the JSON Schemas that are generated from the artifact models."""
    changed = outdated_schemas() if check else write_schemas()
    if json_output:
        print_json({"changed": changed, "written": not check})
    else:
        for name in changed:
            typer.echo(f"{'outdated' if check else 'written'} {name}")
        typer.echo(f"{len(changed)} schemas {'are outdated' if check else 'changed'}.")
    if check and changed:
        raise typer.Exit(CheckFailedError.exit_code)


if __name__ == "__main__":
    app()
