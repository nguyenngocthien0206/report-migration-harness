"""`harness metrics test|render` (SPEC 10, 15.2, 15.3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import JsonOption, RootOption, handles_errors, print_json
from harness.core.config import load_config
from harness.core.project import Project, find_root
from harness.core.semantic.export import unsupported_of
from harness.core.semantic.metrics import resolve, resolve_all
from harness.core.semantic.run import PLATFORM, render_metric, test_metrics
from harness.errors import CheckFailedError, ConfigError

metrics_app = typer.Typer(no_args_is_help=True, help="Test and render the metrics of the packs.")

BindingOption = Annotated[
    list[str] | None,
    typer.Option(
        "--binding", help="Semantic binding to use; repeat it. Default: bindings.semantic."
    ),
]


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


def _bindings(folder: Path, given: list[str] | None) -> list[str]:
    if given:
        return list(dict.fromkeys(given))
    return list(load_config(folder, os.environ).bindings.semantic.default)


@metrics_app.command("test")
@handles_errors
def test(
    refs: Annotated[
        list[str] | None, typer.Argument(help="Metrics as <pack>/<id>[@<major>].")
    ] = None,
    all_metrics: Annotated[bool, typer.Option("--all", help="Test every metric of every pack.")] = (
        False
    ),
    binding: BindingOption = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Run every fixture of the metrics through each semantic binding and compare the bindings."""
    if bool(refs) == all_metrics:
        raise ConfigError("Name metrics as <pack>/<id>, or give --all, not both.")
    folder = _folder(root)
    project = Project.load(folder)
    metrics = resolve_all(project) if all_metrics else [resolve(project, ref) for ref in refs or []]
    if not metrics:
        raise ConfigError("The packs of this project define no metric.")
    bindings = _bindings(folder, binding)
    report = test_metrics(project, metrics, bindings, folder / "build" / "semantic" / "test")
    if json_output:
        print_json(report.as_mapping())
    else:
        for case in report.cases:
            mark = "ok" if case.passed else "FAILED"
            typer.echo(f"{mark} {case.metric} {case.case} ({case.binding})")
            for problem in case.problems:
                typer.echo(f"  - {problem}")
        for item in report.disagreements:
            typer.echo(f"DIFFERENT {item.metric} {item.case}: {' and '.join(item.bindings)}")
            for problem in item.problems:
                typer.echo(f"  - {problem}")
        passed = sum(case.passed for case in report.cases)
        typer.echo(f"{passed}/{len(report.cases)} cases passed with {', '.join(bindings)}.")
    if not report.passed:
        if json_output:
            raise typer.Exit(CheckFailedError.exit_code)
        raise CheckFailedError("Some metric fixtures failed or the bindings disagree.")


@metrics_app.command("render")
@handles_errors
def render(
    ref: Annotated[str, typer.Argument(help="Metric as <pack>/<id>[@<major>].")],
    binding: Annotated[str, typer.Option("--binding", help="Semantic binding.")],
    out: Annotated[
        Path | None,
        typer.Option(help="Output folder. Default: build/semantic/<binding>/duckdb/<pack>__<id>."),
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Render one metric, with its parts, for a semantic binding."""
    folder = _folder(root)
    project = Project.load(folder)
    metric = resolve(project, ref)
    target = out or folder / "build" / "semantic" / binding / PLATFORM / (
        f"{metric.pack}__{metric.metric.id}"
    )
    render_metric(project, metric, binding, target)
    files = sorted(
        path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()
    )
    unsupported = unsupported_of(target)
    if json_output:
        print_json(
            {
                "metric": metric.ref,
                "binding": binding,
                "out": str(target),
                "files": files,
                "unsupported": unsupported,
            }
        )
        return
    typer.echo(f"{metric.ref} rendered with `{binding}` in {target}:")
    for name in files:
        typer.echo(f"  {name}")
    for item in unsupported:
        typer.echo(f"unsupported: {item}")
