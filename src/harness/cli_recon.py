"""`harness recon` and `harness breaks`: tie numbers out and follow what does not (SPEC 25)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import JsonOption, RootOption, caller, handles_errors, print_json
from harness.core.config import load_config
from harness.core.governance.audit import log_event
from harness.core.project import Project, find_root
from harness.core.recon.breaks import ACTIVE, as_listed, break_sla, latest, open_store
from harness.core.recon.generate import catalog, write_catalog
from harness.core.recon.model import Line, Result
from harness.core.recon.report import write_report
from harness.core.recon.run import Run, Selection, run_recons
from harness.core.recon.settle import Update, update_break
from harness.errors import ConfigError

recon_app = typer.Typer(
    no_args_is_help=True, help="Compare every hop of the data, and marts with control figures."
)
breaks_app = typer.Typer(no_args_is_help=True, help="Follow what did not tie out.")
EnvOption = Annotated[str, typer.Option(help="Environment.")]
SHOWN = 20


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


@recon_app.command("generate")
@handles_errors
def generate(root: RootOption = None, json_output: JsonOption = False) -> None:
    """Write the L0, L1 and L2 specs that nobody has to write to build/recon/."""
    folder = _folder(root)
    project = Project.load(folder)
    found = catalog(project, load_config(folder, os.environ))
    for why in found.invalid.values():
        raise ConfigError(why)
    paths = write_catalog(project, found)
    if json_output:
        print_json(
            {
                "generated": [
                    {"id": name, "level": found.specs[name].level, "path": path}
                    for name, path in paths.items()
                ],
                "overridden": sorted(found.overridden),
                "manual": [
                    {"id": name, "reason": why} for name, why in sorted(found.manual.items())
                ],
            }
        )
        return
    for name, path in paths.items():
        typer.echo(f"{name}: {path}")
    for name in sorted(found.overridden):
        typer.echo(f"{name}: hand-written, not generated")
    for name, why in sorted(found.manual.items()):
        typer.echo(f"{name}: write it by hand. {why}")


@recon_app.command("run")
@handles_errors
def run(
    recon: Annotated[str | None, typer.Option("--id", help="One reconciliation.")] = None,
    level: Annotated[str | None, typer.Option(help="L0, L1, L2 or L4.")] = None,
    migration: Annotated[str | None, typer.Option(help="Those of one migration.")] = None,
    wave: Annotated[str | None, typer.Option(help="Those of a wave, such as wave-1.")] = None,
    env: EnvOption = "dev",
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Compare both sides and write a break for everything that does not tie out."""
    folder = _folder(root)
    done = run_recons(
        Project.load(folder),
        load_config(folder, os.environ),
        os.environ,
        Selection(recon, level, migration, wave),
        env,
        datetime.now(UTC),
    )
    if json_output:
        print_json(
            {
                "env": env,
                "status": "ok" if done.passed else "failed",
                "recons": [result.as_mapping() for result in done.results],
                "breaks": done.changes.as_mapping(),
                "skipped": [{"id": name, "reason": why} for name, why in done.skipped],
                "errors": [{"id": name, "message": str(error)} for name, error in done.errors],
            }
        )
    else:
        _print_run(done)
    for name, error in done.errors:
        typer.echo(f"Error: {name}: {error}", err=True)
    if not done.passed:
        raise typer.Exit(done.exit_code)


def _print_run(done: Run) -> None:
    for result in done.results:
        print_result(result)
    for name, why in done.skipped:
        typer.echo(f"{name}: skipped. {why}")
    changes = done.changes.as_mapping()
    counts = ", ".join(f"{len(names)} {what}" for what, names in changes.items() if names)
    if counts:
        typer.echo(f"Breaks: {counts}. See: harness breaks list --env {done.env}")


def print_result(result: Result) -> None:
    """Print one result with the lines that failed."""
    status = "pass" if result.passed else "FAIL"
    agree = len(result.lines) - len(result.failed)
    typer.echo(f"{result.id}: {status}, {agree} of {len(result.lines)} comparisons agree")
    for warning in result.warnings:
        typer.echo(f"  warning: {warning}")
    for line in result.failed[:SHOWN]:
        typer.echo(f"  {_line_text(line)}")
    if len(result.failed) > SHOWN:
        typer.echo(f"  and {len(result.failed) - SHOWN} more")


def _line_text(line: Line) -> str:
    place = ", ".join(f"{key}={value}" for key, value in line.place.items())
    text = f"{line.measure}{f' of {place}' if place else ''}: "
    text += f"left {line.shown(line.left)}, right {line.shown(line.right)}"
    if line.unexplained is not None:
        text += f", unexplained {line.shown(line.unexplained)}"
    cause = f" [{line.root_cause}]" if line.root_cause else ""
    return f"{text}{cause} {line.detail}".rstrip()


@recon_app.command("report")
@handles_errors
def report(
    env: EnvOption = "dev", root: RootOption = None, json_output: JsonOption = False
) -> None:
    """Write the last results as markdown and HTML, with the bridges as waterfalls."""
    paths, results = write_report(_folder(root), env)
    failed = sum(1 for result in results if not result["passed"])
    if json_output:
        print_json({"env": env, "paths": paths, "recons": len(results), "failed": failed})
        return
    for path in paths:
        typer.echo(path)
    typer.echo(f"{len(results)} reconciliations, {failed} failed")


@breaks_app.command("list")
@handles_errors
def list_breaks(
    env: Annotated[str | None, typer.Option(help="Environment. Default: all.")] = None,
    status: Annotated[str | None, typer.Option(help="One status, such as open.")] = None,
    recon: Annotated[str | None, typer.Option(help="One reconciliation.")] = None,
    unsettled: Annotated[
        bool, typer.Option("--open", help="Only those that nobody resolved or accepted.")
    ] = False,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """List breaks, those with the closest deadline first."""
    folder, now = _folder(root), datetime.now(UTC)
    project = Project.load(folder)
    store, sla = open_store(project, load_config(folder, os.environ)), break_sla(project)
    found = [
        as_listed(item, sla, now)
        for name in ([env] if env else store.environments())
        for item in latest(store.read(name)).values()
        if (status is None or item.status == status)
        and (recon is None or item.recon_id == recon)
        and (not unsettled or item.status in ACTIVE)
    ]
    found.sort(key=lambda item: (item["due_at"] is None, item["due_at"] or "", item["id"]))
    if json_output:
        print_json({"breaks": found})
        return
    for item in found:
        late = ", overdue" if item["overdue"] else ""
        place = ", ".join(f"{key}={value}" for key, value in item["partition"].items())
        typer.echo(
            f"{item['id']} {item['severity']} {item['status']}{late}: {item['recon_id']} "
            f"{item['measure']} {place} in {item['env']}, unexplained {item['unexplained']}"
        )
    typer.echo(f"{len(found)} breaks")


@breaks_app.command("show")
@handles_errors
def show(
    name: Annotated[str, typer.Argument(help="Break, such as brk-0123456789ab.")],
    env: EnvOption = "dev",
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Show one break and everything that happened to it."""
    folder, now = _folder(root), datetime.now(UTC)
    project = Project.load(folder)
    store = open_store(project, load_config(folder, os.environ))
    history = [record for record in store.read(env) if record["id"] == name]
    if not history:
        raise ConfigError(f"There is no break `{name}` in `{env}`. See: harness breaks list")
    current = as_listed(latest(history)[name], break_sla(project), now)
    if json_output:
        print_json({"break": current, "history": [dict(record) for record in history]})
        return
    for key, value in current.items():
        typer.echo(f"{key}: {value}")
    typer.echo(f"{len(history)} records")


@breaks_app.command("update")
@handles_errors
def update(
    name: Annotated[str, typer.Argument(help="Break, such as brk-0123456789ab.")],
    status: Annotated[
        str | None, typer.Option(help="open, investigating, explained or accepted.")
    ] = None,
    root_cause: Annotated[str | None, typer.Option(help="Cause, such as mapping.")] = None,
    owner: Annotated[str | None, typer.Option(help="Who works on it.")] = None,
    resolution: Annotated[str | None, typer.Option(help="What was found or decided.")] = None,
    incident: Annotated[str | None, typer.Option(help="Linked incident.")] = None,
    role: Annotated[str | None, typer.Option(help="Your role when you accept it.")] = None,
    env: EnvOption = "dev",
    by: Annotated[str | None, typer.Option(help="You. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Record a cause, an owner or a decision. Only a run resolves a break, only a human accepts."""
    folder, now = _folder(root), datetime.now(UTC)
    who = caller(folder, by)
    config = load_config(folder, os.environ)
    item = Update(who, status, root_cause, owner, resolution, incident, role)
    found = update_break(Project.load(folder), config, os.environ, env, name, item, now)
    log_event(
        folder,
        config,
        "break_accepted" if found.status == status == "accepted" else "break_updated",
        by=who,
        now=now,
        break_id=name,
        recon=found.recon_id,
        env=env,
        status=found.status,
        root_cause=root_cause,
        role=role,
        note=resolution,
    )
    if json_output:
        print_json({"break": found.model_dump(mode="json")})
        return
    typer.echo(f"{name}: {found.status}")
    if status == "accepted" and found.status != "accepted":
        typer.echo("Another role has to accept it too.")
