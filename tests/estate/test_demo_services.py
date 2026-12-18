"""`harness demo` with ports and containers that are already there."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import duckdb
import pytest
from estate_support import ROOT, built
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

from estate.files import Record, project_name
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


@pytest.mark.parametrize("option", ["--api-port", "--sql-port"])
@pytest.mark.parametrize("port", ["0", "-5", "99999"])
def test_an_impossible_port_is_a_usage_error(
    run_tool: Run, tmp_path: Path, option: str, port: str
) -> None:
    if option == "--sql-port" and (reason := missing()):
        pytest.skip(reason)
    root = new_project(tmp_path / "project")
    result = demo(run_tool, root, "setup", "--api-port", str(free_port()), option, port)
    assert result.returncode == 2
    assert f"{option} must be" in json.loads(result.stdout)["error"]["message"]
    assert local_files(root) == {}


def test_a_refused_setup_keeps_the_estate_that_was_there(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    port = free_port()
    try:
        assert demo(run_tool, root, "setup", "--no-docker", "--api-port", str(port)).returncode == 0
        before = local_files(root)
        result = demo(run_tool, root, "setup", "--no-docker", "--api-port", "99999")
        assert result.returncode == 2
        assert local_files(root) == before
        assert answers(port)
    finally:
        clean_up(run_tool, root)


def fake_record(root: Path, **values: Any) -> None:
    record = Record(**values)
    record.save(root)


def without_docker(tmp_path: Path, working: bool) -> dict[str, str]:
    """A PATH with no `docker`, or with one whose daemon does not answer."""
    folder = tmp_path / "bin"
    folder.mkdir()
    if working:
        (folder / "docker").write_text("#!/bin/sh\necho no daemon >&2\nexit 1\n", encoding="utf-8")
        (folder / "docker").chmod(0o755)
    return {"PATH": f"{folder}:/bin" if working else str(folder)}


@pytest.mark.parametrize("working", [False, True], ids=["missing", "stopped"])
@pytest.mark.parametrize("options", [[], ["--no-docker"]], ids=["docker", "no-docker"])
def test_setup_goes_on_when_the_old_container_is_out_of_reach(
    run_tool: Run, tmp_path: Path, working: bool, options: list[str]
) -> None:
    root = new_project(tmp_path / "project")
    fake_record(root, sql_server=True, sql_port=99999)
    path = without_docker(tmp_path, working)
    try:
        arguments = ["setup", *options, "--api-port", str(free_port())]
        result = run_tool("harness", "demo", *arguments, "--root", str(root), "--json", env=path)
        assert result.returncode == 0, result.stderr
        warnings = json.loads(result.stdout)["warnings"]
        assert any(project_name(root) in text for text in warnings)
    finally:
        clean_up(run_tool, root)


@pytest.mark.parametrize("working", [False, True], ids=["missing", "stopped"])
def test_reset_without_docker_keeps_the_record_of_the_container(
    run_tool: Run, tmp_path: Path, working: bool
) -> None:
    root = new_project(tmp_path / "project")
    fake_record(root, sql_server=True)
    path = without_docker(tmp_path, working)
    result = run_tool("harness", "demo", "reset", "--root", str(root), "--json", env=path)
    assert result.returncode == 3
    assert "Docker" in json.loads(result.stdout)["error"]["message"]
    assert Record.load(root) is not None


def test_a_damaged_record_is_a_usage_error(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    for text in ("{", '{"unknown": 1}', "[]"):
        (root / ".local").mkdir(exist_ok=True)
        (root / ".local" / "demo.json").write_text(text, encoding="utf-8")
        result = demo(run_tool, root, "reset")
        assert result.returncode == 2, text
        assert "damaged" in json.loads(result.stdout)["error"]["message"]


def test_a_mutation_that_fails_changes_nothing_and_can_be_repeated(
    run_tool: Run, tmp_path: Path
) -> None:
    root = new_project(tmp_path / "project")
    try:
        port = str(free_port())
        assert demo(run_tool, root, "setup", "--no-docker", "--api-port", port).returncode == 0
        before = read_tables(root)["SalesOrder"].count
        locked = root / ".local" / "legacy" / "mktdb.duckdb"
        with duckdb.connect(str(locked)):
            failed = demo(run_tool, root, "mutate")
        assert failed.returncode == 3
        assert "error" in json.loads(failed.stdout)
        assert read_tables(root)["SalesOrder"].count == before
        again = demo(run_tool, root, "mutate")
        assert again.returncode == 0, again.stderr
        assert read_tables(root)["SalesOrder"].count > before
    finally:
        clean_up(run_tool, root)


def test_reset_never_forgets_an_api_that_still_runs(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    port = free_port()
    token = root / ".local" / "demo-api-token"
    try:
        assert demo(run_tool, root, "setup", "--no-docker", "--api-port", str(port)).returncode == 0
        secret = token.read_text(encoding="utf-8")
        token.unlink()
        result = demo(run_tool, root, "reset")
        assert result.returncode == 3
        record = Record.load(root)
        assert record is not None
        assert str(record.api_pid) in json.loads(result.stdout)["error"]["message"]
        token.write_text(secret, encoding="utf-8")
        assert demo(run_tool, root, "reset").returncode == 0
        assert not answers(port)
    finally:
        clean_up(run_tool, root)


def test_artifacts_lists_files_of_people_and_removes_them_only_on_request(tmp_path: Path) -> None:
    mine = tmp_path / "inventory" / "sources" / "workbooks" / "mine.bas"
    mine.parent.mkdir(parents=True)
    mine.write_text("' mine", encoding="utf-8")
    command = [sys.executable, str(ROOT / "demo" / "generate.py"), "artifacts", "--out"]
    kept = subprocess.run([*command, str(tmp_path)], capture_output=True, text=True, check=True)
    assert "mine.bas" in kept.stdout
    assert mine.exists()
    subprocess.run([*command, str(tmp_path), "--prune"], capture_output=True, check=True)
    assert not mine.exists()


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
