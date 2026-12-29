"""The MCP server: `Session` behind the Model Context Protocol (SPEC 16.3).

Nothing is decided here. The low-level server of the SDK is used, so that every call reaches the
session as the agent sent it: also one with a wrong argument is checked there, and logged.
"""

from __future__ import annotations

import json
import logging
import traceback
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import anyio
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    TextContent,
    Tool,
    ToolAnnotations,
)

from harness import __version__
from harness.core.agent.session import Session
from harness.errors import HarnessError

LOG = logging.getLogger(__name__)
INSTRUCTIONS = (
    "Tools of the report migration harness. Start with get_migration_context. Specs, standards and "
    "verify decide what is correct; humans approve. Sensitive values are masked."
)


def build_server(
    root: Path, *, env: str = "dev", environ: Mapping[str, str] | None = None
) -> Server[Any]:
    """Return a server with the tools that the AI usage policy allows in an environment."""
    session = Session(root, env, environ)

    async def list_tools(_: Any, __: Any) -> ListToolsResult:
        found = await anyio.to_thread.run_sync(session.tools)
        return ListToolsResult(
            tools=[
                Tool(
                    name=item.name,
                    description=item.description,
                    input_schema=item.schema,
                    annotations=ToolAnnotations(
                        read_only_hint=not item.writes,
                        destructive_hint=False,
                        open_world_hint=False,
                    ),
                )
                for item in found
            ]
        )

    async def call_tool(_: Any, params: CallToolRequestParams) -> CallToolResult:
        return await anyio.to_thread.run_sync(_call, session, params.name, params.arguments or {})

    return Server(
        "harness",
        version=__version__,
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def _call(session: Session, name: str, arguments: Mapping[str, Any]) -> CallToolResult:
    try:
        result = session.call(name, arguments)
        text = json.dumps(result, ensure_ascii=False, default=str)
        return CallToolResult(
            content=[TextContent(type="text", text=text)], structured_content=json.loads(text)
        )
    except HarnessError as error:
        said = str(error)
    except Exception as error:
        # The text of an unexpected error can hold data, so only its place is told.
        frame = traceback.extract_tb(error.__traceback__)[-1]
        LOG.error("%s failed: %s at %s:%s", name, type(error).__name__, frame.name, frame.lineno)
        said = f"`{name}` failed unexpectedly ({type(error).__name__}). Tell a human."
    return CallToolResult(content=[TextContent(type="text", text=said)], is_error=True)


def serve(root: Path, *, env: str = "dev", environ: Mapping[str, str] | None = None) -> None:
    """Serve on standard input and output until the client leaves."""
    server = build_server(root, env=env, environ=environ)

    async def run() -> None:
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    anyio.run(run)
