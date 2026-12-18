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

import duckdb

from estate import load_duckdb, load_sqlserver, mock_api, mutate, sources
from estate.artifacts import FOLDERS, generated_files
from estate.data import build
from estate.ddl import DATABASES, SOURCES
from estate.files import LOCAL, Record, remove, write_text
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


def artifacts(out: Path) -> int:
    """Write the generated files of the repository and drop the ones that are gone."""
    files = generated_files()
    for folder in FOLDERS:
        for path in sorted((out / folder).rglob("*")):
            if path.is_file() and path.relative_to(out) not in files:
                path.unlink()
    for name, data in files.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(data)
    return len(files)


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
    if Record.load(root):
        reset(root)
    _check_port(api_port)
    reason = load_sqlserver.unavailable() if docker else "Docker is switched off."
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
        _start_api(root, api_port)
        if server:
            try:
                server.result().load_files()
            except InfrastructureError as error:
                raise InfrastructureError(
                    f"{error}\nTry another --sql-port, or --no-docker to go without SQL Server."
                ) from error
    warnings = [] if reason is None else [f"{reason} {EMULATED}"]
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


def _check_port(port: int) -> None:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((mock_api.HOST, port))
        except (OSError, OverflowError) as error:
            raise ConfigError(f"Port {port} is in use. Choose another --api-port.") from error


def _start_api(root: Path, port: int) -> None:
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


def serve(root: Path, port: int) -> None:
    """Run the touchpoint API until somebody stops it. New rows show up without a restart."""
    if not (root / TOKEN).exists():
        raise ConfigError("Run `harness demo setup` first.")
    token = (root / TOKEN).read_text(encoding="utf-8")
    server = mock_api.make_server(lambda: sources.read_api_rows(root), token, port)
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
    if record.api_port and (root / TOKEN).exists():
        token = (root / TOKEN).read_text(encoding="utf-8")
        if mock_api.request(record.api_port, token, "/shutdown", "POST"):
            stopped.append("api")
            limit = time.monotonic() + API_SECONDS
            while mock_api.request(record.api_port, token, "/touchpoints?limit=1"):
                if time.monotonic() > limit:
                    raise InfrastructureError("The touchpoint API does not stop.")
                time.sleep(0.05)
    if record.sql_server:
        # First, so that a failure keeps the record and `reset` can run again.
        SqlServer.at(root, record.sql_port).stop()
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
    if record.sql_server:
        server = SqlServer.at(root, record.sql_port)
        server.run("SalesDB", [*changes.sqlserver_only, *changes.sales])
        if changes.marketing:
            server.run("MktDB", changes.marketing)
    try:
        load_duckdb.execute(root, "SalesDB", [*changes.duckdb_only, *changes.sales])
        load_duckdb.execute(root, "MktDB", changes.marketing)
    except duckdb.IOException as error:
        raise InfrastructureError(f"A DuckDB file is in use: {error}") from error
    for name, text in changes.files.items():
        write_text(root / name, text)
    if changes.api_rows:
        sources.write_api_rows(root, sources.read_api_rows(root) + changes.api_rows)
    record.mutations += not drift
    record.drifted |= drift
    record.save(root)
    return Result({"status": "ok", "kind": kind, "changes": changes.summary}, changes.summary)
