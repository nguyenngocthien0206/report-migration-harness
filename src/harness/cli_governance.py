"""`harness signoff` and `harness governance` (SPEC 26, 27)."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import (
    JsonOption,
    RootOption,
    caller,
    handles_errors,
    print_findings,
    print_json,
)
from harness.core.artifacts.config import ProjectConfig
from harness.core.config import load_config
from harness.core.governance import actions
from harness.core.governance.audit import log_event
from harness.core.governance.codeowners import PATH as CODEOWNERS
from harness.core.governance.codeowners import differs, render
from harness.core.governance.gate import open_forge, project_judge
from harness.core.governance.judge import Judge, Verdict
from harness.core.governance.membership import audit
from harness.core.governance.model import load_governance
from harness.core.governance.records import record_path
from harness.core.lifecycle import regress
from harness.core.oracle import find_migration
from harness.core.project import Project, find_root
from harness.core.writing import write_text
from harness.errors import CheckFailedError, ConfigError

signoff_app = typer.Typer(no_args_is_help=True, help="Request, record and check sign-offs.")
governance_app = typer.Typer(no_args_is_help=True, help="Generated governance files and audits.")

IdArgument = Annotated[str, typer.Argument(help="Migration id, such as RET-001.")]
GateArgument = Annotated[str, typer.Argument(help="Gate, G1 to G6.")]


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


def _config(folder: Path) -> ProjectConfig | None:
    try:
        return load_config(folder, os.environ)
    except ConfigError:
        return None


def _judge(folder: Path, now: datetime, *, forge: bool = True) -> Judge:
    return project_judge(Project.load(folder), os.environ, now, forge=forge)


@signoff_app.command("request")
@handles_errors
def request(
    migration: Annotated[str | None, typer.Argument(help="Migration id. Not with --wave.")] = None,
    gate: Annotated[str | None, typer.Argument(help="Gate, G1 to G6.")] = None,
    wave: Annotated[
        str | None, typer.Option(help="Request the gate for every migration of a wave.")
    ] = None,
    wave_gate: Annotated[str | None, typer.Option("--gate", help="Gate, with --wave.")] = None,
    evidence: Annotated[list[str] | None, typer.Option(help="Another file to review.")] = None,
    by: Annotated[str | None, typer.Option(help="Who asks. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Write a draft record and a review bundle under build/signoff/. Agents may request."""
    folder, now = _folder(root), datetime.now(UTC)
    if wave is not None:
        if migration is not None or not wave_gate:
            raise ConfigError("Use `--wave W --gate G` without a migration id.")
        gate = wave_gate
    elif migration is None or gate is None or wave_gate is not None:
        raise ConfigError("Name a migration and a gate, or use --wave and --gate.")
    judge = _judge(folder, now, forge=False)
    project = judge.project
    ids = actions.wave_members(project, wave) if wave else [str(migration)]
    who = caller(folder, by)
    done = []
    for name in ids:
        manifest = find_migration(project, name)
        item = actions.request(judge, manifest, str(gate), extra=evidence or [], now=now)
        done.append(item)
        if not wave:
            bundle = actions.write_bundle(
                project, f"build/signoff/{name}/{gate}", f"Sign-off {gate} of {name}", [item]
            )
        log_event(
            folder,
            _config(folder),
            "signoff_requested",
            by=who,
            now=now,
            migration=name,
            gate=gate,
            record=item.path,
        )
    if wave:
        bundle = actions.write_bundle(
            project, f"build/signoff/{wave}/{gate}", f"Sign-off {gate} of wave {wave}", done
        )
    profile = judge.governance.profile
    if json_output:
        print_json(
            {
                "bundle": bundle,
                "profile": profile,
                "records": [
                    {
                        "id": i.migration,
                        "gate": i.gate,
                        "path": i.path,
                        "roles": list(i.roles),
                        "evidence": list(i.evidence),
                    }
                    for i in done
                ],
            }
        )
        return
    for item in done:
        typer.echo(f"{item.path}: requested; roles {', '.join(item.roles)}")
    typer.echo(f"Review bundle: {bundle}")
    typer.echo(_next_step(profile))


def _next_step(profile: str) -> str:
    if profile == "solo":
        return (
            "Next: review the bundle, run `harness signoff record`, then commit the record "
            "signed with your sign-off key."
        )
    return (
        "Next: open a pull request with the record; each approver reviews it on GitHub and "
        "runs `harness signoff record --pr N`."
    )


@signoff_app.command("record")
@handles_errors
def record(
    migration: IdArgument,
    gate: GateArgument,
    role: Annotated[str, typer.Option(help="Your role for this gate.")],
    decision: Annotated[str, typer.Option(help="approve, reject or approve_with_conditions.")],
    condition: Annotated[
        list[str] | None, typer.Option(help='Condition "text|YYYY-MM-DD" (due date).')
    ] = None,
    comment: Annotated[str | None, typer.Option(help="Comment kept in the record.")] = None,
    evidence: Annotated[list[str] | None, typer.Option(help="Another file you reviewed.")] = None,
    pr: Annotated[int | None, typer.Option(help="Pull request you approved (enterprise).")] = None,
    by: Annotated[str | None, typer.Option(help="You. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Add your decision to a requested record. Agents never record."""
    folder, now = _folder(root), datetime.now(UTC)
    who = caller(folder, by)
    if who.startswith("agent:"):
        raise CheckFailedError("An agent never approves (SGN-001). A human runs this command.")
    judge = _judge(folder, now)
    manifest = find_migration(judge.project, migration)
    item = actions.Decision(
        role=role,
        principal=who,
        decision=decision,
        conditions=tuple(actions.parse_condition(text) for text in condition or []),
        comment=comment,
        pr=pr,
        extra=tuple(evidence or []),
    )
    verdict = actions.record(judge, manifest, gate, item, now)
    log_event(
        folder,
        _config(folder),
        "signoff_recorded",
        by=who,
        now=now,
        migration=migration,
        gate=gate,
        role=role,
        decision=decision,
        status=verdict.status,
    )
    if json_output:
        print_json(_verdict(migration, verdict))
        return
    typer.echo(f"{verdict.path}: {decision} by {who} as {role}; status {verdict.status}")
    for problem in verdict.problems:
        typer.echo(f"  - {problem}")
    if judge.governance.profile == "solo":
        typer.echo(
            f'Next: git add {verdict.path} && git commit -S -m "signoff: {migration} {gate}"'
        )


def _verdict(migration: str, verdict: Verdict) -> dict[str, object]:
    return {
        "id": migration,
        "gate": verdict.gate,
        "path": verdict.path,
        "status": verdict.status,
        "valid": verdict.valid,
        "problems": list(verdict.problems),
        "changed": list(verdict.changed),
    }


@signoff_app.command("close")
@handles_errors
def close(
    migration: IdArgument,
    gate: GateArgument,
    condition: Annotated[str, typer.Argument(help="Condition id, such as G1-C1.")],
    by: Annotated[str | None, typer.Option(help="You. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Close a condition once what it asked for is done. Agents never close one."""
    folder, now = _folder(root), datetime.now(UTC)
    who = caller(folder, by)
    if who.startswith("agent:"):
        raise CheckFailedError("Only a human closes a condition.")
    judge = _judge(folder, now, forge=False)
    manifest = find_migration(judge.project, migration)
    actions.close_condition(judge, manifest, gate, condition, now, by=who)
    log_event(
        folder,
        _config(folder),
        "condition_closed",
        by=who,
        now=now,
        migration=migration,
        gate=gate,
        condition=condition,
    )
    if json_output:
        print_json({"id": migration, "gate": gate, "condition": condition, "closed": True})
    else:
        typer.echo(f"{record_path(manifest, gate)}: {condition} closed")


@signoff_app.command("status")
@handles_errors
def status(
    migration: Annotated[str | None, typer.Argument(help="Migration id. Default: all.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Show every record, whether it counts, and why not."""
    judge = _judge(_folder(root), datetime.now(UTC))
    rows = actions.status_rows(
        judge, actions.migrations(judge.project, [migration] if migration else [])
    )
    if json_output:
        print_json({"migrations": rows})
        return
    for row in rows:
        typer.echo(f"{row['id']}: {row['state']}")
        for item in row["signoffs"]:
            mark = "valid" if item["valid"] else "does not count"
            typer.echo(f"  {item['gate']}: {item['status']}, {mark}")
            for problem in item["problems"]:
                typer.echo(f"    - {problem}")


@signoff_app.command("check")
@handles_errors
def check(
    migration: Annotated[str | None, typer.Argument(help="Migration id. Default: all.")] = None,
    apply: Annotated[
        bool, typer.Option("--apply", help="Move each migration back and write the audit log.")
    ] = False,
    by: Annotated[str | None, typer.Option(help="You. Default: Git user.email.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Find migrations past a gate whose evidence changed; --apply moves them back."""
    folder, now = _folder(root), datetime.now(UTC)
    if apply and caller(folder, by).startswith("agent:"):
        raise CheckFailedError("Only a human runs `signoff check --apply`.")
    judge = _judge(folder, now, forge=False)
    found = actions.earliest_regressions(
        judge, actions.migrations(judge.project, [migration] if migration else [])
    )
    rows = []
    for item in found:
        if apply:
            actions.mark_invalidated(judge, item)
            log_event(
                folder,
                _config(folder),
                "signoff_invalidated",
                by="harness",
                now=now,
                migration=item.migration,
                gate=item.gate,
                changed=list(item.changed),
            )
            regress(folder, item.migration, item.to, note=actions.note_of(item), now=now)
        rows.append(
            {
                "id": item.migration,
                "gate": item.gate,
                "from": item.current,
                "to": item.to,
                "changed": list(item.changed),
                "applied": apply,
            }
        )
    if json_output:
        print_json({"regressions": rows})
    else:
        for item in found:
            verb = "moved back" if apply else "must move back"
            typer.echo(
                f"{item.migration}: {item.gate} evidence changed; {verb} {item.current} -> "
                f"{item.to}: {', '.join(item.changed)}"
            )
        if apply and rows:
            typer.echo("Tell the owners and approvers; then request the gate again.")
    if found and not apply:
        raise typer.Exit(1)


@governance_app.command("codeowners")
@handles_errors
def codeowners(
    check_only: Annotated[
        bool, typer.Option("--check", help="Only compare; exit 1 when the file differs (GOV-004).")
    ] = False,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Write .github/CODEOWNERS from governance/roles.yaml and SPEC Appendix C."""
    folder = _folder(root)
    governance = load_governance(Project.load(folder))
    path = folder / CODEOWNERS
    current = path.read_text("utf-8") if path.is_file() else None
    stale = differs(current, governance)
    if not check_only and stale:
        write_text(path, render(governance))
    if json_output:
        print_json({"path": CODEOWNERS, "changed": stale, "written": stale and not check_only})
    elif check_only:
        typer.echo(
            f"{CODEOWNERS}: {'differs from roles.yaml (GOV-004)' if stale else 'up to date'}"
        )
    else:
        typer.echo(f"{CODEOWNERS}: {'written' if stale else 'up to date'}")
    if check_only and stale:
        raise typer.Exit(1)


@governance_app.command("audit")
@handles_errors
def audit_roles(root: RootOption = None, json_output: JsonOption = False) -> None:
    """Check that roles, teams and principals agree."""
    folder = _folder(root)
    governance = load_governance(Project.load(folder))
    reader = None
    if governance.profile == "enterprise":
        reader = open_forge(load_config(folder, os.environ), os.environ)
    findings = list(audit(governance, reader))
    if json_output:
        print_json({"findings": [{"rule": f.rule, "message": f.message} for f in findings]})
    else:
        print_findings(findings)
        typer.echo("governance audit: " + ("failed" if findings else "passed"))
    if findings:
        raise typer.Exit(1)
