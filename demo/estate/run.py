"""What `harness demo` does: set up, reset and change the demo estate of one project folder."""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from estate import load_duckdb, load_sqlserver, mock_api, mutate, sources
from estate.artifacts import FOLDERS, generated_files
from estate.data import build
from estate.ddl import DATABASES, SOURCES
from estate.files import LOCAL, Record, project_name, remove, write_text
from estate.load_sqlserver import SqlServer
from harness.errors import ConfigError, InfrastructureError

GENERATE = Path(__file__).resolve().parents[1] / "generate.py"
TOKEN = LOCAL / "demo-api-token"
TOKEN_VARIABLE = "WEB_ANALYTICS_TOKEN"  # noqa: S105 - the name of a variable
API_SECONDS = 15
EMULATED = "The `live` oracle mode is not available; use emulated oracles."


@dataclass(frozen=True, slots=True)
class Result:
    """What a command reports: data for `--json`, lines for people."""

    data: dict[str, Any]
    lines: list[str]


def artifacts(out: Path, prune: bool = False) -> Result:
    """Write the generated files of the repository. Others in their folders go with `prune`."""
    files = generated_files()
    others = [
        path
        for folder in FOLDERS
        for path in sorted((out / folder).rglob("*"))
        if path.is_file() and path.relative_to(out) not in files
    ]
    for name, data in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
    for path in others if prune else []:
        path.unlink()
    names = [path.relative_to(out).as_posix() for path in others]
    verb = "Removed" if prune else "Not generated (--prune removes it)"
    lines = [f"{len(files)} files written.", *(f"{verb}: {name}" for name in names)]
    return Result({"status": "ok", "written": len(files), "others": names}, lines)


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def setup(
    root: Path, *, docker: bool, scale: int, seed: int, api_port: int, sql_port: int
) -> Result:
    """Build the estate, load it and start the API and SQL Server."""
    started = time.monotonic()
    if scale < 1:
        raise ConfigError("--scale must be 1 or more.")
    if not (root / SOURCES).is_dir():
        raise ConfigError(f"{root} has no {SOURCES.as_posix()}, so this is not the demo project.")
    previous = Record.load(root)
    reason = load_sqlserver.unavailable() if docker else "Docker is switched off."
    if previous is None or previous.api_port != api_port:
        _check_port("--api-port", api_port)
    if reason is None and not (previous and previous.sql_server and previous.sql_port == sql_port):
        _check_port("--sql-port", sql_port)
    warnings = [] if reason is None else [f"{reason} {EMULATED}"]
    if previous:
        _stop_api(root, previous)
        _check_port("--api-port", api_port)
        if previous.sql_server:
            try:
                SqlServer.at(root).stop()
            except InfrastructureError:
                if reason is None:
                    raise
                warnings.append(
                    f"The old SQL Server container {project_name(root)} could not be removed."
                )
        remove(root, previous)
    record = Record(
        scale=scale, seed=seed, api_port=api_port, sql_server=reason is None, sql_port=sql_port
    )
    record.add(root, *load_duckdb.planned_files(root), root / TOKEN, root / sources.API_DATA)
    record.add(root, root / load_sqlserver.PASSWORD)
    if reason is None and not load_sqlserver.image_present():
        _say("Pulling the SQL Server image. This happens once and can take minutes.")
    with ThreadPoolExecutor(max_workers=1) as pool:
        # SQL Server needs some seconds to start, so build the data meanwhile.
        server: Future[SqlServer] | None = None
        if reason is None:
            server = pool.submit(SqlServer.start, root, sql_port)
        estate = build(scale, seed)
        load_duckdb.write_csv(root, estate)
        load_duckdb.load(root)
        drops = sources.drop_files(estate)
        record.add(root, *(root / name for name in drops))
        for name, text in drops.items():
            write_text(root / name, text)
        sources.write_api_rows(root, sources.api_rows(estate))
        record.api_pid = _start_api(root, api_port)
        record.save(root)
        if server:
            try:
                server.result().load_files()
            except InfrastructureError as error:
                raise InfrastructureError(
                    f"{error}\nTry another --sql-port, or --no-docker to go without SQL Server."
                ) from error
    databases = {
        name: f"{load_duckdb.FOLDER.as_posix()}/{name.lower()}.duckdb" for name in DATABASES
    }
    seconds = round(time.monotonic() - started, 1)
    api = {"url": f"http://{mock_api.HOST}:{api_port}/touchpoints", "token_file": TOKEN.as_posix()}
    live = (
        {"port": sql_port, "password_file": load_sqlserver.PASSWORD.as_posix()}
        if reason is None
        else None
    )
    data = {
        "status": "ok",
        "databases": databases,
        "file_drops": {"folder": sources.DROPS.as_posix(), "files": len(drops)},
        "api": api,
        "sql_server": live,
        "warnings": warnings,
        "seconds": seconds,
    }
    lines = [f"DuckDB      {path}" for path in databases.values()]
    lines += [
        f"File drops  {sources.DROPS.as_posix()} ({len(drops)} days)",
        f"API         {api['url']} (token in {api['token_file']})",
    ]
    if live:
        lines.append(
            f"SQL Server  127.0.0.1:{sql_port} (password of sa in {live['password_file']})"
        )
    lines += [f"Warning: {text}" for text in warnings]
    return Result(data, [*lines, f"Ready in {seconds} s."])


def _check_port(option: str, port: int) -> None:
    if not 1 <= port <= 65535:
        raise ConfigError(f"{option} must be from 1 to 65535.")
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((mock_api.HOST, port))
        except OSError as error:
            raise ConfigError(f"Port {port} is in use. Choose another {option}.") from error


def _start_api(root: Path, port: int) -> int:
    """Start the API as a process of its own and return the process id."""
    token = os.environ.get(TOKEN_VARIABLE) or secrets.token_urlsafe(24)
    write_text(root / TOKEN, token, private=True)
    command = [sys.executable, str(GENERATE), "serve", "--root", str(root), "--api-port", str(port)]
    process = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # it outlives this command
    )
    limit = time.monotonic() + API_SECONDS
    while mock_api.request(port, token, "/touchpoints?limit=1") is None:
        if process.poll() is not None or time.monotonic() > limit:
            process.kill()
            raise InfrastructureError(f"The touchpoint API did not start on port {port}.")
        time.sleep(0.05)
    return process.pid


def _stop_api(root: Path, record: Record) -> bool:
    """Stop the API of this project. Return whether it was running."""
    port = record.api_port
    if port is None or mock_api.name_at(port) != project_name(root):
        return False
    token = root / TOKEN
    if token.exists():
        mock_api.request(port, token.read_text(encoding="utf-8"), "/shutdown", "POST")
    limit = time.monotonic() + (API_SECONDS if token.exists() else 0)
    while mock_api.name_at(port) is not None:
        if time.monotonic() > limit:
            raise InfrastructureError(
                f"The touchpoint API on port {port} does not stop. End process {record.api_pid}"
                " and try again."
            )
        time.sleep(0.05)
    return True


def serve(root: Path, port: int) -> None:
    """Run the touchpoint API until somebody stops it. New rows show up without a restart."""
    if not (root / TOKEN).exists():
        raise ConfigError("Run `harness demo setup` first.")
    token = (root / TOKEN).read_text(encoding="utf-8")
    name = project_name(root)
    server = mock_api.make_server(lambda: sources.read_api_rows(root), token, port, name)
    with server, suppress(KeyboardInterrupt):
        server.serve_forever(poll_interval=0.1)


def _record(root: Path) -> Record:
    record = Record.load(root)
    if record is None:
        raise ConfigError("There is no demo estate here. Run `harness demo setup` first.")
    return record


def reset(root: Path) -> Result:
    """Stop what `setup` started and remove the files that it wrote."""
    record = _record(root)
    stopped = []
    if _stop_api(root, record):
        stopped.append("api")
    if record.sql_server:
        # First, so that a failure keeps the record and `reset` can run again.
        SqlServer.at(root).stop()
        stopped.append("sql_server")
    removed = remove(root, record)
    data = {"status": "ok", "removed": removed, "stopped": stopped}
    return Result(data, [f"{len(removed)} files removed.", *(f"Stopped {s}." for s in stopped)])


def change(root: Path, *, drift: bool, gap: bool) -> Result:
    """Change the legacy sources: one more day, a schema change, or rows that a load misses."""
    record = _record(root)
    if drift and record.drifted:
        raise ConfigError("The schema was already changed. Run `harness demo setup` to start over.")
    kind = "drift" if drift else "gap" if gap else "day"
    changes = mutate.drift() if drift else mutate.gap(record) if gap else mutate.daily(record)
    record.add(root, *(root / name for name in changes.files))
    sales = [*changes.duckdb_only, *changes.sales]
    # DuckDB commits only after SQL Server did, so a failure leaves both as they were.
    with load_duckdb.changed(root, {"SalesDB": sales, "MktDB": changes.marketing}):
        if record.sql_server:
            statements = ["USE SalesDB", *changes.sqlserver_only, *changes.sales]
            statements += ["USE MktDB", *changes.marketing]
            SqlServer.at(root, record.sql_port).run("master", statements)
        record.mutations += not drift
        record.drifted |= drift
    record.save(root)
    for name, text in changes.files.items():
        write_text(root / name, text)
    if changes.api_rows:
        sources.write_api_rows(root, sources.read_api_rows(root) + changes.api_rows)
    return Result({"status": "ok", "kind": kind, "changes": changes.summary}, changes.summary)
