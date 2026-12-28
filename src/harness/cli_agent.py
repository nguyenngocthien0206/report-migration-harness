"""`harness mcp serve` (SPEC 16.3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer

from harness.cli_common import RootOption, handles_errors
from harness.core.project import find_root
from harness.errors import ConfigError

mcp_app = typer.Typer(no_args_is_help=True, help="Serve the tools of the harness to agents (MCP).")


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
    folder = Path(os.path.realpath(root or find_root(Path.cwd())))
    serve(folder, env=env)
