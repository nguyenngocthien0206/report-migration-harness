"""`harness refdata`: the impact of a change of reference data, and its approval (SPEC 33)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import JsonOption, RootOption, caller, handles_errors, print_json
from harness.core.config import load_config
from harness.core.governance.audit import log_event
from harness.core.governance.deciding import Decision, parse_condition
from harness.core.governance.gate import open_forge
from harness.core.governance.model import load_governance
from harness.core.modes import setting
from harness.core.project import Project, find_root
from harness.core.refdata import approval
from harness.core.refdata.impact import Impact, impact_of
from harness.core.refdata.report import as_mapping, write_report
from harness.core.transform.state import now as run_time
from harness.errors import CheckFailedError

refdata_app = typer.Typer(
    no_args_is_help=True, help="Show what a change of reference data moves, and approve it."
)

IdArgument = Annotated[
    str, typer.Argument(help="Reference table, such as ref.telco.recharge_channel_map.")
]
BaseOption = Annotated[
    str | None,
    typer.Option(help="Branch or commit to compare with. Default: HARNESS_BASE_REF, else main."),
]


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


def _impact(
    folder: Path, name: str, base: str | None, run_at: datetime | None = None
) -> tuple[Project, Impact, str]:
    run_at = run_at.astimezone(UTC).replace(tzinfo=None) if run_at else run_time()
    project = Project.load(folder)
    ref = base or setting(folder, "HARNESS_BASE_REF", os.environ) or "main"
    impact = impact_of(project, load_config(folder, os.environ), name, ref, run_at)
    return project, impact, write_report(folder, impact)


@refdata_app.command("impact")
@handles_errors
def impact(
    name: IdArgument,
    base: BaseOption = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Build every affected mart with the old and the new data, and report the difference."""
    _, found, report = _impact(_folder(root), name, base)
    if json_output:
        print_json(as_mapping(found))
        return
    _print_impact(found)
    typer.echo(f"Report: {report}")


def _print_impact(found: Impact) -> None:
    for note in found.notes:
        typer.echo(note)
    for mart in found.marts:
        typer.echo(
            f"{mart.contract}: {mart.rows_added} rows added, {mart.rows_removed} removed, "
            f"{mart.rows_changed} changed"
        )
        for item in mart.measures:
            typer.echo(f"  {item.column}: {item.before or '-'} -> {item.after}")
    if found.control_figures_moved:
        typer.echo("Rows of a mart behind a control figure moved, so the data owner approves too.")


@refdata_app.command("request")
@handles_errors
def request(
    name: IdArgument,
    base: BaseOption = None,
    by: Annotated[str | None, typer.Option(help="Who asks. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Compute the impact and write a draft approval record. Agents may request."""
    folder, now = _folder(root), datetime.now(UTC).replace(microsecond=0)
    who = caller(folder, by)
    governance = load_governance(Project.load(folder))
    project, found, report = _impact(folder, name, base, now)
    path, record = approval.request(project, governance, found, now)
    moved = found.control_figures_moved
    roles = approval.need_of(project, governance, name, control_figures=moved).roles
    log_event(
        folder,
        load_config(folder, os.environ),
        "refdata_requested",
        by=who,
        now=now,
        refdata=name,
        record=path,
        change=record.change.to,
    )
    if json_output:
        print_json(
            {
                "refdata": name,
                "path": path,
                "roles": list(roles),
                "change": record.change.model_dump(by_alias=True),
                "report": report,
            }
        )
        return
    _print_impact(found)
    typer.echo(f"{path}: requested; roles {', '.join(roles)}")
    typer.echo(f"Report: {report}")
    typer.echo(f"Next: review the report, then a human runs `harness refdata approve {name}`.")


@refdata_app.command("approve")
@handles_errors
def approve(
    name: IdArgument,
    role: Annotated[str, typer.Option(help="Your role, such as data_steward.")],
    decision: Annotated[str, typer.Option(help="approve, reject or approve_with_conditions.")],
    condition: Annotated[
        list[str] | None, typer.Option(help='Condition "text|YYYY-MM-DD" (due date).')
    ] = None,
    comment: Annotated[str | None, typer.Option(help="Comment kept in the record.")] = None,
    pr: Annotated[int | None, typer.Option(help="Pull request you approved (enterprise).")] = None,
    base: BaseOption = None,
    by: Annotated[str | None, typer.Option(help="You. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Add your decision to a requested record. Agents never approve.

    In `solo` the impact is computed again first, and must be the one of the record.
    """
    folder, now = _folder(root), datetime.now(UTC)
    who = caller(folder, by)
    if who.startswith("agent:"):
        raise CheckFailedError("An agent never approves (SGN-001). A human runs this command.")
    project = Project.load(folder)
    governance = load_governance(project)
    config = load_config(folder, os.environ)
    reader = open_forge(config, os.environ) if governance.profile == "enterprise" else None
    item = Decision(
        role=role,
        principal=who,
        decision=decision,
        conditions=tuple(parse_condition(text) for text in condition or []),
        comment=comment,
        pr=pr,
    )
    # An `enterprise` approver may not have the data: the review on the forge protects the draft.
    again = (
        (lambda at: _impact(folder, name, base, at)[1]) if governance.profile == "solo" else None
    )
    verdict = approval.approve(project, governance, name, item, now, reader, again)
    log_event(
        folder,
        config,
        "refdata_approved",
        by=who,
        now=now,
        refdata=name,
        role=role,
        decision=decision,
        status=verdict.status,
    )
    if json_output:
        print_json(_verdict(verdict))
        return
    typer.echo(f"{verdict.path}: {decision} by {who} as {role}; status {verdict.status}")
    for problem in verdict.problems:
        typer.echo(f"  - {problem}")
    if governance.profile == "solo":
        typer.echo(f'Next: git add {verdict.path} && git commit -S -m "refdata: approve {name}"')


def _verdict(verdict: approval.Verdict) -> dict[str, object]:
    return {
        "refdata": verdict.refdata,
        "path": verdict.path,
        "status": verdict.status,
        "valid": verdict.valid,
        "problems": list(verdict.problems),
    }


@refdata_app.command("status")
@handles_errors
def status(
    names: Annotated[
        list[str] | None, typer.Argument(help="Reference tables. Default: all.")
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Show whether the version of each table is approved. Exit 1 when one is not."""
    folder, now = _folder(root), datetime.now(UTC)
    project = Project.load(folder)
    governance = load_governance(project)
    reader = None
    if governance.profile == "enterprise":
        reader = open_forge(load_config(folder, os.environ), os.environ)
    found = [
        approval.judge(project, governance, name, now=now, reader=reader)
        for name in approval.names_of(project, names or [])
    ]
    passed = all(item.valid for item in found)
    if json_output:
        print_json({"passed": passed, "refdata": [_verdict(item) for item in found]})
    else:
        for item in found:
            mark = "valid" if item.valid else "does not count"
            typer.echo(f"{item.refdata}: {item.status}, {mark}")
            for problem in item.problems:
                typer.echo(f"  - {problem}")
    if not passed:
        raise typer.Exit(CheckFailedError.exit_code)
