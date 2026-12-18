"""`harness demo`: runs the generator of the demo estate (SPEC 15.6, 22.1).

The generator uses DuckDB, openpyxl and Docker, so it lives in `demo/` and not in the package.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors
from harness.core.project import find_root
from harness.errors import ConfigError

demo_app = typer.Typer(no_args_is_help=True, help="Set up and change the synthetic legacy estate.")
NEEDS = ("duckdb", "openpyxl")


def _generate(command: str, root: Path | None, json_output: bool, *options: str) -> None:
    """Run `demo/generate.py` of the project and end with its exit code."""
    folder = (root or find_root(Path.cwd())).resolve()
    script = folder / "demo" / "generate.py"
    if not script.is_file():
        raise ConfigError(f"{folder} has no demo/generate.py. Run this in the harness repository.")
    if any(importlib.util.find_spec(name) is None for name in NEEDS):
        raise ConfigError(f"The demo needs {' and '.join(NEEDS)}. Run: uv sync --extra dev-all")
    arguments = [command, "--root", str(folder), *options, *(["--json"] if json_output else [])]
    result = subprocess.run([sys.executable, str(script), *arguments], check=False)  # noqa: S603
    if result.returncode:
        raise typer.Exit(result.returncode)


@demo_app.command("setup")
@handles_errors
def setup(
    no_docker: Annotated[
        bool, typer.Option("--no-docker", help="Skip SQL Server and use emulated oracles.")
    ] = False,
    scale: Annotated[int, typer.Option(min=1, help="Multiplies the number of rows.")] = 1,
    api_port: Annotated[int, typer.Option(help="Port of the touchpoint API.")] = 8765,
    sql_port: Annotated[int, typer.Option(help="Port of SQL Server.")] = 14330,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Build the estate, load the databases and start the API and SQL Server.

    Starting SQL Server accepts the Microsoft licence terms of its Developer edition.
    """
    options = ["--scale", str(scale), "--api-port", str(api_port), "--sql-port", str(sql_port)]
    _generate("setup", root, json_output, *options, *(["--no-docker"] if no_docker else []))


@demo_app.command("reset")
@handles_errors
def reset(root: RootOption = None, json_output: JsonOption = False) -> None:
    """Stop the API and SQL Server and remove the files that `setup` wrote."""
    _generate("reset", root, json_output)


@demo_app.command("mutate")
@handles_errors
def mutate(
    drift: Annotated[
        bool, typer.Option("--drift", help="Add a column and widen a type instead.")
    ] = False,
    gap: Annotated[
        bool, typer.Option("--gap", help="Add rows that an incremental load misses instead.")
    ] = False,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Add one more day of changes to the legacy sources."""
    if drift and gap:
        raise ConfigError("Use --drift or --gap, not both.")
    options = ["--drift"] if drift else ["--gap"] if gap else []
    _generate("mutate", root, json_output, *options)
