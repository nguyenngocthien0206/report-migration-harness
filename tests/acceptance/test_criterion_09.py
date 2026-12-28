"""SPEC 24 criterion 9: "MCP tool tests pass, incl. masking and write rejection", and the last
bullet of criterion 17: "the MCP server refuses data above the `ai_usage` classification ceiling".

Through the real protocol: the client of the MCP SDK talks to the server of the harness, once over
the pipes of a `harness mcp serve` process, as an agent does, and otherwise in memory. The attacks
one by one are in `tests/agent/`.
"""

# ruff: noqa: S608 - SQL of this file is built from its own constants
from __future__ import annotations

import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp_types import CallToolResult

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))

import mcp_support
from mcp_support import (
    HASHED,
    LEGACY_DB,
    ORDERS,
    PEOPLE,
    TOOLS,
    canaries_in,
    changed,
    tool_calls,
    tree,
    yaml_edit,
)

from git_repo import MANIFEST, GitRepo

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
repo = mcp_support.repo

NAMES = "select CustomerID, FullName, Phone, Segment from dbo.Customer order by Segment"

type Work = Callable[[Client], Awaitable[None]]


def in_memory(root: Path, work: Work, **options: Any) -> None:
    """Run some calls against a server in this process."""
    from harness.agent.server import build_server

    async def main() -> None:
        async with Client(build_server(root, **options)) as client:
            await work(client)

    anyio.run(main)


def text_of(result: CallToolResult) -> str:
    """Everything the agent reads: every content block and the structured result."""
    return result.model_dump_json()


def data_of(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, text_of(result)
    data = result.structured_content
    assert isinstance(data, dict)
    return data


async def query(client: Client, sql: str) -> CallToolResult:
    return await client.call_tool("query_legacy", {"connection": "salesdb", "sql": sql})


async def use_everything(client: Client, root: Path) -> None:
    """The criterion in one conversation: the tools, a masked query and refused ones."""
    listed = await client.list_tools()
    assert sorted(tool.name for tool in listed.tools) == sorted(TOOLS)
    for tool in listed.tools:
        assert tool.description
        assert tool.input_schema["type"] == "object"
    schema = next(tool.input_schema for tool in listed.tools if tool.name == "query_legacy")
    assert set(schema["properties"]) == {"connection", "sql", "max_rows"}
    assert set(schema["required"]) == {"connection", "sql"}

    found = data_of(await client.call_tool("list_migrations", {}))
    assert [item["id"] for item in found["migrations"]] == ["RET-001"]

    rows = data_of(await query(client, NAMES))["rows"]
    assert len(rows) == len(PEOPLE)
    for row, person in zip(rows, PEOPLE, strict=True):
        assert HASHED.fullmatch(row[0])
        assert HASHED.fullmatch(row[1])
        assert row[2:] == ["[redacted]", person.segment]

    before = (root / LEGACY_DB).read_bytes()
    for sql in ("delete from dbo.Customer", "select Segment from dbo.Customer; drop table dbo.X"):
        refused = await query(client, sql)
        assert refused.is_error, sql
        assert len(text_of(refused)) > 40, "the agent has to learn why"
    assert (root / LEGACY_DB).read_bytes() == before

    above = await query(client, "select SealedNote from dbo.Customer")
    assert above.is_error
    assert "SealedNote" in text_of(above)
    assert canaries_in(text_of(above)) == []


def test_criterion_9_over_the_pipes_of_a_real_server(repo: GitRepo) -> None:
    """As `.mcp.json` starts it. One stray `print` would break the protocol."""
    before = tree(repo.root)
    server = StdioServerParameters(
        command=str(Path(sys.executable).parent / "harness"),
        args=["mcp", "serve", "--root", str(repo.root), "--env", "dev"],
        env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"},
        cwd=repo.root,
    )

    async def main() -> None:
        with anyio.fail_after(90):
            async with Client(server) as client:
                await use_everything(client, repo.root)

    anyio.run(main)
    found = changed(before, tree(repo.root))
    assert {path for path in found if not path.startswith(".harness/")} == set()
    assert [line["tool"] for line in tool_calls(repo.root)] == ["list_migrations"] + [
        "query_legacy"
    ] * 4


def test_criterion_9_in_memory(repo: GitRepo) -> None:
    async def work(client: Client) -> None:
        await use_everything(client, repo.root)

    in_memory(repo.root, work)


def test_criterion_17_data_above_the_ceiling_is_refused(repo: GitRepo) -> None:
    """The same query before and after the approved policy lowers the ceiling to `public`."""
    segments = "select Segment from dbo.Customer"

    async def allowed(client: Client) -> None:
        rows = data_of(await query(client, segments))["rows"]
        assert sorted(row[0] for row in rows) == [person.segment for person in PEOPLE]

    async def refused(client: Client) -> None:
        for sql in (segments, "select * from dbo.Customer"):
            result = await query(client, sql)
            assert "seg-" not in text_of(result), sql
        assert (await query(client, segments)).is_error
        target = {"sql": f"select region_code from {ORDERS}"}
        assert (await client.call_tool("query_target", target)).is_error

    in_memory(repo.root, allowed)
    yaml_edit(
        repo.root / mcp_support.AI_USAGE,
        lambda data: data.update(max_unmasked_classification="public"),
    )
    repo.commit_to_base()
    in_memory(repo.root, refused)


def test_an_environment_that_is_not_allowed_offers_no_tool(repo: GitRepo) -> None:
    async def work(client: Client) -> None:
        assert (await client.list_tools()).tools == []

    in_memory(repo.root, work, env="prod")


def test_no_tool_changes_a_state(repo: GitRepo) -> None:
    before = (repo.root / MANIFEST).read_bytes()

    async def work(client: Client) -> None:
        asked = {"migration": "RET-001", "to": "verified", "reason": "All steps are green."}
        assert data_of(await client.call_tool("request_state_change", asked))["gate"] == "G3"

    in_memory(repo.root, work)
    assert (repo.root / MANIFEST).read_bytes() == before


def test_an_unexpected_error_shows_nothing_of_itself(
    repo: GitRepo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bug in a tool can carry a row or an address in its text."""
    from harness.core.agent.session import Session

    def crash(*_: object, **__: object) -> dict[str, Any]:
        raise RuntimeError(f"row {PEOPLE[0].row}")

    monkeypatch.setattr(Session, "call", crash)

    async def work(client: Client) -> None:
        result = await client.call_tool("list_migrations", {})
        assert result.is_error
        assert canaries_in(text_of(result)) == []

    in_memory(repo.root, work)
