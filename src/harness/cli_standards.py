"""`harness standards check|list` (SPEC 14, step V1)."""

from __future__ import annotations

import json
import os
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.git import prefix_in_repository
from harness.core.project import Project, find_root
from harness.core.standards import StandardsReport, check_standards, effective_rules
from harness.core.standards.sarif import to_sarif
from harness.core.writing import write_text
from harness.errors import CheckFailedError, ConfigError

standards_app = typer.Typer(no_args_is_help=True, help="Check organization rules (SPEC 14).")


class Format(StrEnum):
    """Output formats of `standards check`."""

    TEXT = "text"
    JSON = "json"
    SARIF = "sarif"


def _today(value: str | None) -> date:
    if value is None:
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ConfigError(f"--today must be a date like 2026-12-22, not {value!r}.") from error


def _root(root: Path | None, paths: list[Path]) -> Path:
    for path in paths:
        if not path.exists():
            raise ConfigError(f"{path} does not exist.")
    return Path(os.path.realpath(root or find_root(paths[0] if paths else Path.cwd())))


@standards_app.command("check")
@handles_errors
def check(
    paths: Annotated[
        list[Path] | None,
        typer.Argument(help="Files or folders to report on. Default: the whole project."),
    ] = None,
    output_format: Annotated[
        Format, typer.Option("--format", help="Output format.", case_sensitive=False)
    ] = Format.TEXT,
    output: Annotated[
        Path | None, typer.Option("--output", help="Write the report to this file.")
    ] = None,
    today: Annotated[
        str | None, typer.Option("--today", help="Day of the check (YYYY-MM-DD). Default: today.")
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Run every rule with its layer; apply waivers. Exit 1 when an error is left."""
    chosen = paths or []
    folder = _root(root, chosen)
    # A path that is the project folder itself means the whole project.
    selected = [path for path in chosen if Path(os.path.realpath(path)) != folder]
    report = check_standards(folder, selected, today=_today(today), env=os.environ)
    kind = Format.JSON if json_output else output_format
    text = _render(report, kind, prefix_in_repository(folder) if kind == Format.SARIF else "")
    if output is not None:
        write_text(output, text)
    else:
        typer.echo(text, nl=False)
    if not report.passed:
        raise typer.Exit(CheckFailedError.exit_code)


def _render(report: StandardsReport, kind: Format, prefix: str = "") -> str:
    if kind == Format.SARIF:
        log = to_sarif(report, prefix)
        return json.dumps(log, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if kind == Format.JSON:
        return json.dumps(_json(report), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    lines: list[str] = []
    for item in report.findings:
        finding = item.finding
        waived = f" (waived by {item.waived_by})" if item.waived_by else ""
        lines.append(
            f"{finding.location}: {finding.severity} {finding.rule} [{item.layer}]: "
            f"{finding.message}{waived}"
        )
        if finding.hint:
            lines.append(f"    {finding.hint}")
    blocking = sum(item.blocking for item in report.findings)
    lines.append(f"{len(report.findings)} findings, {blocking} blocking.")
    return "\n".join(lines) + "\n"


def _json(report: StandardsReport) -> dict[str, Any]:
    return {
        "status": "pass" if report.passed else "fail",
        "root": str(report.root),
        "today": report.today.isoformat(),
        "findings": [
            {
                "rule": item.finding.rule,
                "severity": item.finding.severity,
                "message": item.finding.message,
                "hint": item.finding.hint,
                "location": item.finding.location,
                "layer": item.layer,
                "waived_by": item.waived_by,
            }
            for item in report.findings
        ],
    }


@standards_app.command("list")
@handles_errors
def list_rules(root: RootOption = None, json_output: JsonOption = False) -> None:
    """List every rule with the layer that defines it and what checks it."""
    rules = effective_rules(Project.load(_root(root, [])))
    rows = [
        {
            "id": rule_id,
            "title": effective.rule.title,
            "severity": effective.rule.severity,
            "layer": effective.layer,
            "source": effective.source,
            "checked_by": effective.checked_by,
        }
        for rule_id, effective in rules.items()
    ]
    if json_output:
        print_json({"rules": rows})
        return
    for row in rows:
        typer.echo(
            f"{row['id']} {row['severity']:<7} {row['layer']:<10} {row['checked_by']:<28} "
            f"{row['title']}"
        )
