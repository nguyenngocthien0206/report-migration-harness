"""`harness demo` with ports and containers that are already there."""

from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

import pytest
from estate_support import built
from test_demo_cli import (
    Run,
    answers,
    clean_up,
    free_port,
    local_files,
    new_project,
    read_api,
    read_tables,
)
from test_sqlserver import missing

from estate.files import Record
from estate.load_sqlserver import SqlServer


def demo(run_tool: Run, root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return run_tool("harness", "demo", *arguments, "--root", str(root), "--json")


def test_a_second_setup_starts_over(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    first_port, second_port = free_port(), free_port()
    try:
        first = demo(run_tool, root, "setup", "--no-docker", "--api-port", str(first_port))
        assert first.returncode == 0, first.stderr
        assert demo(run_tool, root, "mutate").returncode == 0
        second = demo(run_tool, root, "setup", "--no-docker", "--api-port", str(second_port))
        assert second.returncode == 0, second.stderr
        assert not answers(first_port), "the first API still runs"
        assert read_tables(root)["SalesOrder"].count == len(built().rows("SalesDB", "SalesOrder"))
        touchpoints = read_api(root, second_port)
        assert touchpoints is not None
        assert len(touchpoints) == len(built().rows("MktDB", "Touchpoint"))
    finally:
        clean_up(run_tool, root)


def test_a_port_in_use_is_reported_and_nothing_is_written(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = taken.getsockname()[1]
        result = demo(run_tool, root, "setup", "--no-docker", "--api-port", str(port))
    assert result.returncode == 2
    assert "--api-port" in json.loads(result.stdout)["error"]["message"]
    assert local_files(root) == {}


def test_the_commands_keep_sql_server_in_step(run_tool: Run, tmp_path: Path) -> None:
    if reason := missing():
        pytest.skip(reason)
    root = new_project(tmp_path / "project")
    sql_port = free_port()
    ports = ("--api-port", str(free_port()), "--sql-port", str(sql_port))
    server = SqlServer.at(root, sql_port)
    try:
        result = demo(run_tool, root, "setup", *ports)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert output["warnings"] == []
        assert output["sql_server"]["port"] == sql_port
        password = (root / output["sql_server"]["password_file"]).read_text(encoding="utf-8")
        assert password not in result.stdout + result.stderr
        for kind in ([], ["--gap"], ["--drift"], []):
            changed = demo(run_tool, root, "mutate", *kind)
            assert changed.returncode == 0, changed.stderr
        tables = read_tables(root)
        for name in ("SalesOrder", "SalesOrderLine"):
            ((count,),) = server.call("SalesDB", f"SELECT COUNT(*) FROM dbo.{name}")  # noqa: S608
            assert int(count or 0) == tables[name].count
        channels = server.call(
            "SalesDB", "SELECT COUNT(*) FROM dbo.SalesOrder WHERE SalesChannel = 'ONLINE'"
        )
        assert channels != [["0"]], "orders after the drift fill the new column"
        record = Record.load(root)
        assert record is not None
        assert record.sql_server
        assert demo(run_tool, root, "reset").returncode == 0
        left = ["docker", "ps", "--all", "--quiet", "--filter", f"name={server.project}"]
        assert subprocess.run(left, capture_output=True, text=True, check=True).stdout == ""
        assert local_files(root) == {}
    finally:
        if Record.load(root):
            server.stop()
        clean_up(run_tool, root)
