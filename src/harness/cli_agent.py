"""`harness mcp serve` and `harness agent prepare|run|batch` (SPEC 16.3, 16.6)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any

import typer

from harness.cli_common import (
    AGENT_VARIABLES,
    JsonOption,
    RootOption,
    handles_errors,
    print_json,
)
from harness.core.agent.rehearsal import default_folder, prepare
from harness.core.agent.runner import run_agent, run_batch
from harness.core.project import find_root
from harness.errors import CheckFailedError, ConfigError, RefusedError

mcp_app = typer.Typer(no_args_is_help=True, help="Serve the tools of the harness to agents (MCP).")
agent_app = typer.Typer(no_args_is_help=True, help="Let agents run migrations (SPEC 16.6).")

MigrationArgument = Annotated[str, typer.Argument(help="Migration id, such as RET-001.")]
RunnerOption = Annotated[
    str, typer.Option("--runner", help="Runner of `agent.runners` in harness.yaml.")
]


def _folder(root: Path | None) -> Path:
    return Path(os.path.realpath(root or find_root(Path.cwd())))


def _only_people(what: str) -> None:
    """An agent that starts agents, or that prepares its own test, checks itself."""
    if any(os.environ.get(name) for name in AGENT_VARIABLES):
        raise RefusedError(f"Only a human may {what}.")


@mcp_app.command("serve")
@handles_errors
def serve_tools(
    env: Annotated[str, typer.Option(help="Environment the tools read.")] = "dev",
    root: RootOption = None,
) -> None:
    """Serve the tools on standard input and output, for one agent session.

    What an agent may call and see is in `governance/policies/ai_usage.yaml`. Values above its
    ceiling are masked, and every call is written to the audit log.
    """
    try:
        from harness.agent.server import serve
    except ModuleNotFoundError as error:
        raise ConfigError(f"The MCP server needs the Python package `{error.name}`.") from error
    serve(_folder(root), env=env)


@agent_app.command("prepare")
@handles_errors
def prepare_copy(
    migration: MigrationArgument,
    to: Annotated[
        Path | None,
        typer.Option("--to", help="New folder. Default: <project>-<id> next to the project."),
    ] = None,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Copy the project to try an agent on a migration that is already solved.

    The copy starts at `specified`, without the mart, the evidence, the tests, the reference
    solutions and the Git history. It is made from the last commit. Refused for agents.
    """
    _only_people("prepare a rehearsal")
    folder = _folder(root)
    target = to.resolve() if to is not None else default_folder(folder, migration)
    made = prepare(folder, migration, target, os.environ)
    if json_output:
        print_json(
            {
                "migration": migration,
                "folder": str(made.folder),
                "removed": list(made.removed),
                "problems": list(made.problems),
            }
        )
        return
    typer.echo(f"{migration} is ready in {made.folder}, at `specified`. Left out of the copy:")
    for name in made.removed:
        typer.echo(f"  {name}")
    for problem in made.problems:
        typer.echo(f"Warning: G2 does not count in the copy, so V13 may stay red. {problem}")
    typer.echo(f"Next: cd {made.folder} && uv sync --extra dev-all, then start your agent there.")


@agent_app.command("run")
@handles_errors
def run_one(
    migration: MigrationArgument,
    runner: RunnerOption,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Let an agent work on a migration in a Git worktree until verify is green.

    It stops early after `agent.limits.max_iterations`, when `budget_minutes` are over, after two
    red runs with the same symptom, or when the agent touched an approved file. Exit 0 only when
    verify is green. Nothing is approved, pushed or merged. Refused for agents.
    """
    _only_people("start an agent")
    result = run_agent(_folder(root), migration, runner, os.environ).as_mapping()
    if json_output:
        print_json(result)
    else:
        _show(result)
    if result["stop"] != "green":
        raise typer.Exit(CheckFailedError.exit_code)


@agent_app.command("batch")
@handles_errors
def run_many(
    migrations: Annotated[list[str], typer.Argument(help="Migration ids.")],
    runner: RunnerOption,
    jobs: Annotated[int, typer.Option("--jobs", help="How many run at the same time.")] = 2,
    root: RootOption = None,
    json_output: JsonOption = False,
) -> None:
    """Run several migrations, each like `harness agent run`. Exit 1 when one is not green."""
    _only_people("start an agent")
    results = run_batch(_folder(root), migrations, runner, os.environ, jobs)
    if json_output:
        print_json({"runs": results})
    else:
        for result in results:
            _show(result)
    if any(result["stop"] != "green" for result in results):
        raise typer.Exit(CheckFailedError.exit_code)


def _show(result: dict[str, Any]) -> None:
    if "error" in result:
        typer.echo(f"{result['migration']}: not started. {result['error']}")
        return
    detail = f" {result['detail']}" if result["detail"] else ""
    count = len(result["iterations"])
    typer.echo(f"{result['migration']}: {result['stop']} after {count} iterations.{detail}")
    typer.echo(f"  branch {result['branch']}, worktree {result['worktree']}")
    typer.echo(f"  logs {result['logs']}")
