"""`harness transform build` and the transform part of `harness plan`."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.config import load_config
from harness.core.project import Project, find_root
from harness.core.transform.plan import TransformPlan, as_mapping, plan_transform
from harness.core.transform.run import BuildReport, build_transforms
from harness.core.transform.state import parse_run_at
from harness.errors import CheckFailedError

transform_app = typer.Typer(no_args_is_help=True, help="Build transforms into the target.")


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


@transform_app.command("build")
@handles_errors
def build(
    ids: Annotated[
        list[str] | None,
        typer.Argument(
            help="Transforms, such as tr.mart.retail.monthly_net_revenue. Default: all."
        ),
    ] = None,
    binding: Annotated[
        str | None,
        typer.Option(help="Another binding than the preferred one. It writes to sandbox schemas."),
    ] = None,
    env: Annotated[str, typer.Option(help="Environment. Only dev, on the local DuckDB.")] = "dev",
    full_refresh: Annotated[
        bool,
        typer.Option(
            "--full-refresh",
            help="Build relations that keep rows from nothing. Histories lose their versions.",
        ),
    ] = False,
    run_at: Annotated[
        str | None,
        typer.Option(
            help="Time of the run, ISO 8601, UTC without an offset. Histories start and close "
            "versions at it. Default: now."
        ),
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Build transforms and the ones they read, then check each result against its contract."""
    folder = _folder(root)
    report = build_transforms(
        Project.load(folder),
        load_config(folder, os.environ),
        list(ids or []),
        binding=binding,
        env=env,
        full_refresh=full_refresh,
        run_at=parse_run_at(run_at) if run_at is not None else None,
    )
    if json_output:
        print_json(as_build_mapping(report))
    else:
        _print_build(report)
    if not report.passed:
        raise typer.Exit(CheckFailedError.exit_code)


def as_build_mapping(report: BuildReport) -> dict[str, Any]:
    """Return the report for `--json`."""
    return {
        "env": report.env,
        "binding": report.binding,
        "run_at": f"{report.run_at.isoformat()}Z" if report.run_at else None,
        "passed": report.passed,
        "refdata": [
            {
                "id": item.id,
                "relation": item.relation,
                "rows": item.rows,
                "passed": item.passed,
                "checks": [asdict(check) for check in item.checks],
            }
            for item in report.refdata
        ],
        "transforms": [
            {
                "id": item.id,
                "binding": item.binding,
                "relation": item.relation,
                "materialization": item.materialization,
                "build": item.build,
                "rows": item.rows,
                "passed": item.passed,
                "checks": [asdict(check) for check in item.checks],
                "warnings": item.warnings,
            }
            for item in report.transforms
        ],
    }


def _print_build(report: BuildReport) -> None:
    for item in (*report.refdata, *report.transforms):
        typer.echo(f"{item.id}: {item.rows} rows in {item.relation} ({item.materialization})")
        for check in item.checks:
            typer.echo(f"  {check.check}: {'ok' if check.passed else 'failed, ' + check.detail}")
        for warning in item.warnings:
            typer.echo(f"  Warning: {warning}")
    if report.transforms:
        typer.echo(f"Binding {report.binding}, rendered in {report.transforms[0].build}")


def plan_command(name: str, platform: str | None, root: Path | None, json_output: bool) -> None:
    """Show which transform binding each platform would use, and what is not supported."""
    folder = _folder(root)
    plans = plan_transform(Project.load(folder), load_config(folder, os.environ), name, platform)
    if json_output:
        print_json(as_mapping(name, plans))
    else:
        typer.echo(f"{name}: transform")
        for item in plans:
            _print_plan(item)
    if not all(item.passed for item in plans):
        raise typer.Exit(CheckFailedError.exit_code)


def _print_plan(item: TransformPlan) -> None:
    typer.echo(f"{item.platform:<12} {item.binding or '-'}")
    for found in item.considered:
        for reason in found.reasons:
            typer.echo(f"    not {found.binding}: {reason}")
    for part in item.physical:
        if not part.supported and not part.optional:
            typer.echo(f"    Error: `{part.item}` is not supported: {part.detail}.")
    for warning in item.warnings:
        typer.echo(f"    Warning: {warning}")
