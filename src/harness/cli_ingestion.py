"""`harness discover`, `harness plan` and `harness ingest run`: from a source into landing."""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.cli_recon import print_result
from harness.cli_report import plan_report_command
from harness.cli_transform import plan_command
from harness.core.config import load_config
from harness.core.discovery import Request, discover
from harness.core.ingestion.run import RunReport, run_ingestion
from harness.core.planner import PlatformPlan, as_mapping, plan_ingestion
from harness.core.project import Project, find_root
from harness.core.recon.breaks import Changes
from harness.core.recon.model import Result
from harness.core.recon.run import run_after_load
from harness.errors import CheckFailedError

ingest_app = typer.Typer(no_args_is_help=True, help="Load source objects into landing.")
SpecArgument = Annotated[str, typer.Argument(help="Ingestion spec, such as ing.salesdb.orders.")]
PlanArgument = Annotated[
    str, typer.Argument(help="Ingestion spec, transform or report, such as ing.salesdb.orders.")
]


def project_folder(root: Path | None) -> Path:
    """Return the project folder without links, so that paths below it can be compared."""
    return Path(os.path.realpath(root or find_root(Path.cwd())))


@handles_errors
def discover_source(
    connection: Annotated[str, typer.Argument(help="Connection of harness.yaml.")],
    schema: Annotated[str, typer.Option(help="Database schema. Default: that of the server.")] = "",
    tables: Annotated[str, typer.Option(help="Tables, with commas. Default: all.")] = "",
    from_lineage: Annotated[
        str, typer.Option(help="Migration whose legacy report reads the tables.")
    ] = "",
    pattern: Annotated[str, typer.Option(help="For files, such as 'orders_*.csv'.")] = "",
    endpoint: Annotated[str, typer.Option(help="For an API, such as /orders.")] = "",
    record_path: Annotated[str, typer.Option(help="Where the answer has its records.")] = "",
    name: Annotated[str, typer.Option(help="Name of the records of files and APIs.")] = "",
    domain: Annotated[
        str, typer.Option(help="Second part of the contract id. Default: the connection.")
    ] = "",
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Draft sys.* contracts from a database, files or an API. Existing ones are only compared."""
    folder = project_folder(root)
    names = tuple(filter(None, (part.strip() for part in tables.split(","))))
    request = Request(
        connection=connection,
        domain=domain,
        schema=schema,
        tables=names,
        lineage=from_lineage,
        pattern=pattern,
        endpoint=endpoint,
        record_path=record_path,
        name=name,
    )
    found = discover(Project.load(folder), load_config(folder, os.environ), os.environ, request)
    if json_output:
        print_json(asdict(found))
        return
    for draft in found.written:
        typer.echo(f"{draft.path}: {draft.columns} columns, {draft.rows} rows")
    for known in found.existing:
        typer.echo(f"{known.path}: exists, {len(known.differences)} differences")
        for text in known.differences:
            typer.echo(f"  {text}")
    for warning in found.warnings:
        typer.echo(f"Warning: {warning}")


@handles_errors
def plan(
    spec: PlanArgument,
    platform: Annotated[
        str | None, typer.Option(help="One platform. Default: every enabled one.")
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Show which binding a spec, a transform or a report would use, and what is missing."""
    if spec.startswith("tr."):
        plan_command(spec, platform, root, json_output)
        return
    if spec.startswith("rpt."):
        plan_report_command(spec, platform, root, json_output)
        return
    folder = project_folder(root)
    project = Project.load(folder)
    job, plans = plan_ingestion(project, load_config(folder, os.environ), spec, platform)
    if json_output:
        print_json(as_mapping(job, plans))
    else:
        typer.echo(f"{job.spec}: {job.source.type} source ({job.source_system})")
        asked = ", ".join(f"{key} {value}" for key, value in plans[0].requested.items())
        typer.echo(f"Asks for: {asked}")
        for item in plans:
            _print_plan(item)
    if not all(item.passed for item in plans):
        raise typer.Exit(CheckFailedError.exit_code)


def _print_plan(item: PlatformPlan) -> None:
    other = f", then {item.fallback}" if item.fallback else ""
    typer.echo(f"{item.platform:<12} {item.binding or '-':<18} {item.choice}{other}")
    for found in item.considered:
        for reason in found.reasons:
            typer.echo(f"    not {found.binding}: {reason}")
    for part in item.physical:
        if not part.supported and not part.optional:
            typer.echo(f"    Error: `{part.item}` is not supported: {part.detail}.")
    for warning in item.warnings:
        typer.echo(f"    Warning: {warning}")


@ingest_app.command("run")
@handles_errors
def run(
    spec: SpecArgument,
    binding: Annotated[
        str | None,
        typer.Option(help="Another binding than the planned one. It lands in a sandbox schema."),
    ] = None,
    env: Annotated[str, typer.Option(help="Environment. Only dev, on the local DuckDB.")] = "dev",
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Load what is new at the source into landing, then compare both sides (L0)."""
    folder = project_folder(root)
    project = Project.load(folder)
    config = load_config(folder, os.environ)
    report = run_ingestion(project, config, os.environ, spec, binding=binding, env=env)
    result, changes = run_after_load(project, config, os.environ, report, datetime.now(UTC))
    if json_output:
        print_json(_as_mapping(report, result, changes))
    else:
        _print_report(report, result, changes)
    if not report.passed or not (result is None or result.passed):
        raise typer.Exit(CheckFailedError.exit_code)


def _as_mapping(report: RunReport, result: Result | None, changes: Changes) -> dict[str, Any]:
    def plain(value: Any) -> Any:
        return value if value is None or isinstance(value, int | str) else str(value)

    return {
        "spec": report.spec,
        "binding": report.binding,
        "platform": report.platform,
        "env": report.env,
        "relation": report.relation,
        "build": report.build,
        "status": "ok" if report.passed and (result is None or result.passed) else "failed",
        "rows": {"loaded": report.result.rows},
        "files": list(report.result.items),
        "schema_changes": [asdict(change) for change in report.changes],
        "reconciliation": {
            "level": "L0",
            "passed": report.reconciled,
            "checks": [
                {
                    "check": item.check,
                    "scope": item.scope,
                    "source": plain(item.source),
                    "landing": plain(item.landing),
                    "passed": item.passed,
                }
                for item in report.checks
            ],
            "partitions": [line.as_mapping() for line in result.failed] if result else [],
            "breaks": changes.as_mapping(),
        },
        "quality": [asdict(item) for item in report.quality],
        "warnings": report.warnings,
    }


def _print_report(report: RunReport, result: Result | None, changes: Changes) -> None:
    typer.echo(f"{report.spec}: {report.result.rows} rows into {report.relation}")
    typer.echo(f"Binding {report.binding} on {report.platform}, rendered in {report.build}")
    for name in report.result.items:
        typer.echo(f"  Loaded {name}")
    for change in report.changes:
        typer.echo(f"  Schema change: {change.detail} Policy: {change.policy}.")
    for warning in report.warnings:
        typer.echo(f"  Warning: {warning}")
    failed = [item for item in report.checks if not item.passed]
    typer.echo(f"L0: {len(report.checks) - len(failed)} of {len(report.checks)} checks agree")
    for item in failed:
        where = f" of {item.scope}" if item.scope else ""
        typer.echo(f"  {item.check}{where}: source {item.source}, landing {item.landing}")
    for quality in report.quality:
        outcome = "ok" if quality.passed else f"failed ({quality.detail or 'see L0'})"
        typer.echo(f"  {quality.check}: {outcome}")
    if result is not None and not result.passed:
        print_result(result)
    if new := len(changes.opened) + len(changes.reopened):
        typer.echo(f"{new} new breaks. See: harness breaks list --env {report.env}")
