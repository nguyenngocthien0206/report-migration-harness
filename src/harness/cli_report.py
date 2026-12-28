"""`harness report render|test` (SPEC 40)."""

from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.artifacts.config import ProjectConfig
from harness.core.config import load_config
from harness.core.project import Project, find_root
from harness.core.report.plan import plan_report
from harness.core.report.run import PLATFORM, Reports, check_all, check_built, render
from harness.core.transform.schemas import Prefixes, default_binding
from harness.core.verify.scope import sandbox_prefix
from harness.errors import CheckFailedError, ConfigError

report_app = typer.Typer(no_args_is_help=True, help="Render reports and check their numbers.")

BindingOption = Annotated[
    list[str] | None,
    typer.Option("--binding", help="Report binding to use; repeat it. Default: bindings.report."),
]
ParameterOption = Annotated[
    list[str] | None, typer.Option("--param", help="A parameter as name=value; repeat it.")
]
EnvOption = Annotated[str, typer.Option(help="Environment whose marts are read.")]
SandboxOption = Annotated[
    bool,
    typer.Option("--sandbox", help="Read what `harness verify` built for the report's migration."),
]
OUT = "build/reports"


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


def _parameters(given: list[str] | None) -> dict[str, str]:
    found = {}
    for item in given or []:
        name, equals, value = item.partition("=")
        if not equals or not name:
            raise ConfigError(f"`{item}` is no parameter. Write it as name=value.")
        found[name] = value
    return found


@report_app.command("render")
@handles_errors
def render_command(
    report: Annotated[str, typer.Argument(help="The report, such as rpt.retail.<name>.")],
    binding: BindingOption = None,
    param: ParameterOption = None,
    env: EnvOption = "dev",
    sandbox: SandboxOption = False,
    out: Annotated[Path | None, typer.Option(help=f"Output folder. Default: {OUT}.")] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Write a report with each binding. The numbers come from the marts of the environment."""
    folder = _folder(root)
    config = load_config(folder, os.environ)
    layer = config.bindings.report
    names = list(dict.fromkeys(binding or [*layer.default, *layer.render]))
    if not names:
        raise ConfigError("harness.yaml names no report binding. Give one with --binding.")
    source = _source(Project.load(folder), config, env, report, sandbox=sandbox)
    job, results = source.get(report, _parameters(param))
    base = (out if out is not None else folder / OUT) / job.id
    files: list[str] = []
    for name in names:
        result = render(folder, job, results, name, base / name)
        files += [_shown(base / name / file, folder) for file in result.files]
    if json_output:
        print_json({"ok": True, "report": job.id, "files": files})
        return
    for file in files:
        typer.echo(file)


@report_app.command("test")
@handles_errors
def test(
    reports: Annotated[list[str] | None, typer.Argument(help="Reports to test.")] = None,
    all_reports: Annotated[bool, typer.Option("--all", help="Test every report.")] = False,
    binding: BindingOption = None,
    param: ParameterOption = None,
    build: Annotated[
        bool, typer.Option("--build", help="Build the rendered sites too. Needs Node and network.")
    ] = False,
    env: EnvOption = "dev",
    sandbox: SandboxOption = False,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Render each report and compare what every binding shows with the computed numbers."""
    if bool(reports) == all_reports:
        raise ConfigError("Name reports as rpt.<domain>.<name>, or give --all, not both.")
    folder = _folder(root)
    project = Project.load(folder)
    config = load_config(folder, os.environ)
    ids = sorted(project.ids("report")) if all_reports else list(dict.fromkeys(reports or []))
    if not ids:
        raise ConfigError("This project has no report.")
    if unknown := [name for name in ids if name not in project.ids("report")]:
        raise ConfigError(f"Unknown report `{unknown[0]}`.")
    layer = config.bindings.report
    names = list(dict.fromkeys(binding or [*layer.default, *layer.render]))
    problems: dict[str, list[str]] = {name: [] for name in ids}
    notes: dict[str, list[str]] = {name: [] for name in ids}

    def problem(name: str, message: str) -> None:
        problems[name].append(message)

    values = _parameters(param) or None
    work = folder / "build" / "reports" / "test"
    for name in ids:
        source = _source(project, config, env, name, sandbox=sandbox)
        for item in check_all(source, [(name, values)], names, work / name, problem):
            if build:
                check_built(item, *source.get(name, values))
            for finding in item.findings:
                listed = notes if finding.severity == "warning" else problems
                listed[name].append(finding.message)
    ok = not any(problems.values())
    if json_output:
        found: list[dict[str, Any]] = [
            {
                "report": name,
                "ok": not problems[name],
                "problems": problems[name],
                "notes": notes[name],
            }
            for name in ids
        ]
        print_json({"ok": ok, "bindings": names, "reports": found})
        if not ok:
            raise typer.Exit(CheckFailedError.exit_code)
    else:
        for name in ids:
            typer.echo(f"{name}: {'ok' if not problems[name] else 'different'}")
            for text in problems[name]:
                typer.echo(f"  {text}")
            for text in notes[name]:
                typer.echo(f"  note: {text}")
        typer.echo(f"{sum(not p for p in problems.values())}/{len(ids)} with {', '.join(names)}.")
    if not ok:
        raise CheckFailedError("A report shows other numbers than its spec asks for.")


def _source(
    project: Project, config: ProjectConfig, env: str, report: str, *, sandbox: bool
) -> Reports:
    """Return where a report reads its marts: the environment, or the sandbox of its migration."""
    if not sandbox:
        return Reports(project, config, env)
    path = next((item.path for item in project.of("report") if item.data.get("id") == report), "")
    owners = sorted(
        str(manifest.data.get("id"))
        for manifest in project.of("manifest")
        if path in (manifest.data.get("reports") or [])
    )
    if not owners:
        raise ConfigError(f"No migration lists `{report}` in `reports`, so it has no sandbox.")
    base, binding = sandbox_prefix(config, owners[0]), default_binding(config, PLATFORM)
    return Reports(project, config, env, binding, Prefixes(f"{base}{binding}_", base))


def plan_report_command(
    report: str, platform: str | None, root: Path | None, json_output: bool
) -> None:
    """Show every report binding for a report; `harness plan` calls this."""
    folder = _folder(root)
    plans = plan_report(Project.load(folder), load_config(folder, os.environ), report, platform)
    if json_output:
        print_json({"report": report, "bindings": [asdict(item) for item in plans]})
    else:
        typer.echo(report)
        for item in plans:
            typer.echo(f"{item.binding:<12} {item.use or '-':<8} {item.status}")
            for reason in item.reasons:
                typer.echo(f"    {reason}")
    if any(item.use == "default" and item.reasons for item in plans):
        raise typer.Exit(CheckFailedError.exit_code)


def _shown(path: Path, folder: Path) -> str:
    try:
        return path.resolve().relative_to(folder).as_posix()
    except ValueError:
        return path.as_posix()
