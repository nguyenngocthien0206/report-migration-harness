"""Command line interface of the harness.

Exit codes: 0 pass, 1 check failed, 2 config or usage, 3 infrastructure.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.table import Table

from harness import __version__
from harness.cli_agent import agent_app, mcp_app
from harness.cli_common import (
    JsonOption,
    RootOption,
    caller,
    handles_errors,
    print_findings,
    print_json,
)
from harness.cli_demo import demo_app
from harness.cli_governance import governance_app, signoff_app
from harness.cli_ingestion import discover_source, ingest_app, plan
from harness.cli_inventory import extract, inventory_app
from harness.cli_metrics import metrics_app
from harness.cli_oracle import oracle_app
from harness.cli_packs import packs_app
from harness.cli_recon import breaks_app, recon_app
from harness.cli_refdata import refdata_app
from harness.cli_report import report_app
from harness.cli_sql import sql_app
from harness.cli_standards import standards_app
from harness.cli_transform import transform_app
from harness.cli_verify import verify
from harness.cli_workbook import workbook_app
from harness.core.doctor import overall_status, run_checks
from harness.core.guard import check_changes, check_path
from harness.core.lifecycle import blockers, gate_of, next_state, set_state
from harness.core.lint import lint as run_lint
from harness.core.oracle import find_migration, oracle_hash, recorded_hash
from harness.core.project import Project, find_root
from harness.core.protection import protected_by_state
from harness.core.registry import discover_bindings, is_installed
from harness.core.schemas import outdated_schemas, write_schemas
from harness.errors import CheckFailedError, ConfigError, InfrastructureError

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__)
bindings_app = typer.Typer(no_args_is_help=True, help="Inspect registered bindings.")
app.add_typer(bindings_app, name="bindings")
schemas_app = typer.Typer(no_args_is_help=True, help="Manage generated JSON Schemas.")
app.add_typer(schemas_app, name="schemas")
state_app = typer.Typer(no_args_is_help=True, help="Show and change the state of a migration.")
app.add_typer(state_app, name="state")
app.add_typer(demo_app, name="demo")

# Exit code that tells a hook to block (SPEC 16.4).
HOOK_BLOCK = 2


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
    root: RootOption = None,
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
        print_findings(report.findings)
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


@app.command()
@handles_errors
def guard(
    base: Annotated[
        str | None, typer.Option(help="Check all changes since this branch or commit (CI).")
    ] = None,
    label: Annotated[list[str] | None, typer.Option(help="Label of the pull request.")] = None,
    hook: Annotated[
        bool, typer.Option("--hook", help="Answer an agent hook about --path.")
    ] = False,
    path: Annotated[str | None, typer.Option(help="File an agent wants to edit.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Refuse changes to approved oracles (SPEC 16.4)."""
    folder = root or find_root(Path.cwd())
    if hook:
        if path is None or base is not None:
            raise ConfigError("--hook needs --path, and no --base.")
        reason = check_path(folder, path, os.environ)
        if reason:
            typer.echo(f"guard-hook-block {reason}", err=True)
            raise typer.Exit(HOOK_BLOCK)
        typer.echo("guard-hook-ok")
        return
    if base is None or path is not None:
        raise ConfigError("Use --base REF, or --hook --path FILE.")
    report = check_changes(folder, base, label or [])
    if json_output:
        print_json(
            {
                "status": "pass" if report.passed else "fail",
                "base": report.base,
                "label": report.approved,
                "changed": len(report.changed),
                "findings": [asdict(finding) for finding in report.findings],
            }
        )
    else:
        print_findings(report.findings)
        typer.echo(f"{len(report.changed)} files changed, {len(report.findings)} findings.")
    if not report.passed:
        raise typer.Exit(CheckFailedError.exit_code)


@state_app.command("show")
@handles_errors
def show_state(
    migration: Annotated[str, typer.Argument(help="Migration id, such as RET-001.")],
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Show the state, what blocks the next one, and what is protected."""
    project = Project.load(root or find_root(Path.cwd()))
    manifest = find_migration(project, migration)
    recorded = recorded_hash(manifest)
    oracle = None
    if recorded:
        current = oracle_hash(project, manifest, recorded[1])
        oracle = {"recorded": recorded[2], "current": current, "matches": recorded[2] == current}
    target = next_state(manifest)
    gate = gate_of(manifest, target) if target else None
    reasons = blockers(project, manifest, target) if target else []
    status = manifest.data.get("status")
    protected = sorted(protected_by_state(project, manifest))
    if json_output:
        print_json(
            {
                "id": migration,
                "status": status,
                "oracle_hash": oracle,
                "next": target and {"state": target, "gate": gate, "blockers": reasons},
                "protected": protected,
            }
        )
        return
    typer.echo(f"{migration}: {status}")
    if oracle:
        typer.echo(f"oracle: {'unchanged' if oracle['matches'] else 'CHANGED since its approval'}")
    if target:
        typer.echo(f"next: {target}" + (f" (gate {gate})" if gate else ""))
        for reason in reasons:
            typer.echo(f"  - {reason}")
    typer.echo(f"protected files: {len(protected)}")
    for name in protected:
        typer.echo(f"  {name}")


@state_app.command("set")
@handles_errors
def change_state(
    migration: Annotated[str, typer.Argument(help="Migration id, such as RET-001.")],
    state: Annotated[str, typer.Argument(help="The state to enter.")],
    by: Annotated[
        str | None, typer.Option(help="Who does it. Default: the e-mail in the Git configuration.")
    ] = None,
    note: Annotated[str | None, typer.Option(help="Reason, kept in the history.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Move a migration to another state, if its entry criteria hold."""
    folder = root or find_root(Path.cwd())
    who = caller(folder, by)
    before = set_state(folder, migration, state, by=who, note=note, now=datetime.now(UTC))
    if json_output:
        print_json({"id": migration, "from": before, "to": state, "by": who})
    else:
        typer.echo(f"{migration}: {before} -> {state}")


app.add_typer(sql_app, name="sql")
app.add_typer(inventory_app, name="inventory")
app.command()(extract)
app.command("discover")(discover_source)
app.command()(plan)
app.add_typer(ingest_app, name="ingest")
app.add_typer(transform_app, name="transform")
app.add_typer(signoff_app, name="signoff")
app.add_typer(recon_app, name="recon")
app.add_typer(breaks_app, name="breaks")
app.add_typer(refdata_app, name="refdata")
app.add_typer(oracle_app, name="oracle")
app.add_typer(governance_app, name="governance")
app.add_typer(packs_app, name="packs")
app.add_typer(metrics_app, name="metrics")
app.add_typer(report_app, name="report")
app.add_typer(standards_app, name="standards")
app.command("verify")(verify)
app.add_typer(workbook_app, name="workbook")
app.add_typer(mcp_app, name="mcp")
app.add_typer(agent_app, name="agent")


if __name__ == "__main__":
    app()
