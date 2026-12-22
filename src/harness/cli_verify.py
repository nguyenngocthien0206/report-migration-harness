"""`harness verify <ID>`: the verification pipeline of SPEC 11, with its evidence (SPEC 5.10)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.project import find_root
from harness.core.verify import ORDER, Outcome, parse_steps, run_verify
from harness.errors import CheckFailedError, ConfigError

LAYERS = ("transform",)


def _binding(values: list[str] | None) -> str | None:
    """Read `--binding transform=dbt`; only the transform layer is chosen here."""
    chosen: str | None = None
    for value in values or []:
        layer, sep, name = value.partition("=")
        if not sep or not name or layer not in LAYERS:
            raise ConfigError(f"--binding takes `transform=<binding>`, not {value!r}.")
        chosen = name
    return chosen


@handles_errors
def verify(
    migration: Annotated[str, typer.Argument(help="Migration id, such as RET-001.")],
    steps: Annotated[
        str | None,
        typer.Option("--steps", help="Steps to run: V1-V7, V3,V6 or V5b. Default: all."),
    ] = None,
    binding: Annotated[
        list[str] | None,
        typer.Option("--binding", help="Binding of V5 as layer=name, such as transform=dbt."),
    ] = None,
    platform: Annotated[
        str, typer.Option("--platform", help="Platform; only the reference engine runs.")
    ] = "duckdb",
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Run the verification steps of a migration in its sandbox and write its evidence.

    V1 to V5 stop at the first failure; V6 and V7 always run on what was built. Exit 0 when every
    step that ran passed, 1 when one failed.
    """
    chosen = ORDER if steps is None else parse_steps(steps)
    outcome = run_verify(
        Path(os.path.realpath(root or find_root(Path.cwd()))),
        migration,
        steps=chosen,
        transform_binding=_binding(binding),
        platform=platform,
        environ=os.environ,
    )
    if json_output:
        print_json(outcome.evidence)
    else:
        _show(outcome)
    if not outcome.passed:
        failed = [s["id"] for s in outcome.evidence["steps"] if s["status"] == "fail"]
        typer.echo(f"{migration}: {', '.join(failed)} failed. See {outcome.path}.", err=True)
        raise typer.Exit(CheckFailedError.exit_code)


def _show(outcome: Outcome) -> None:
    for step in outcome.evidence["steps"]:
        typer.echo(f"{step['id']:<4} {step['name']:<20} {step['status']}")
        for finding in step["findings"]:
            _finding(finding)
        if step.get("note") and step["status"] != "skipped":
            typer.echo(f"     note: {step['note']}")
    if all(step["status"] == "skipped" for step in outcome.evidence["steps"]):
        typer.echo("Nothing ran: every step was skipped. Choose steps with --steps V1-V7.")
    typer.echo(f"{outcome.evidence['status']}: evidence in {outcome.path}")


def _finding(finding: dict[str, Any]) -> None:
    where = f"{finding['location']}: " if finding.get("location") else ""
    typer.echo(f"     {where}{finding['severity']} {finding['rule']}: {finding['message']}")
    if finding.get("hint"):
        typer.echo(f"       {finding['hint']}")
