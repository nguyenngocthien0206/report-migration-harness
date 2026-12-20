"""SEC-003 for ingestion: a secret never shows up in any output, file or request to a stranger.

Each secret holds a word that is nowhere else. The tests look for this word in both output streams,
in every file of the project and in the home folder, also inside archives and database tables.
"""

from __future__ import annotations

import base64
import gzip
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import replace
from pathlib import Path

import duckdb
import pytest
from estate_project import Done, Project, Results, create, demo_api, parallel

from harness.core.registry import discover_bindings

SALES, TOUCH = "ing.salesdb.sales_order", "ing.web_analytics_api.touchpoint"
WORD = "kanari7f3e9"  # survives every encoding of the characters around it
TOKEN = f"tok/{WORD}+x=="
PASSWORD = f"p%40s-{WORD}%2F9"


def bindings(source_type: str) -> list[str]:
    return [
        info.name
        for info in discover_bindings("ingestion")
        if info.target_status == "full" and source_type in info.source_types
    ]


def contents(path: Path) -> Iterator[bytes]:
    """Everything that a file says, also what is packed or inside a database."""
    raw = path.read_bytes()
    yield raw
    if raw[:2] == b"\x1f\x8b":
        yield gzip.decompress(raw)
    if path.suffix != ".duckdb":
        return
    with duckdb.connect(str(path), read_only=True) as connection:
        tables = connection.execute(
            "select table_schema, table_name from information_schema.tables"
        ).fetchall()
        for schema, table in tables:
            rows = connection.execute(f'select * from "{schema}"."{table}"').fetchall()  # noqa: S608
            yield repr(rows).encode()
            # dlt keeps its state in a text column: JSON, packed and written in base64.
            for value in [v for row in rows for v in row if isinstance(v, str) and len(v) > 40]:
                with suppress(ValueError, zlib.error):
                    yield zlib.decompress(base64.b64decode(value, validate=True))


def leaks(project: Project, done: Done) -> list[str]:
    """Places that hold the word, as it is or in base64."""
    shapes = [WORD.encode(), *(base64.b64encode(b"x" * n + WORD.encode())[4:-4] for n in range(3))]
    found = [name for name in ("out", "err") if WORD in getattr(done, name)]
    for folder in (project.root, project.home):
        files = [p for p in sorted(folder.rglob("*")) if p.is_file() and not p.is_symlink()]
        found += [
            str(path.relative_to(folder.parent))
            for path in files
            if WORD in path.name or any(s in text for text in contents(path) for s in shapes)
        ]
    return found


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Project:
    return create(tmp_path_factory.mktemp("secrets") / "pristine")


def test_the_search_finds_a_secret(tmp_path: Path) -> None:
    """Otherwise every test below would pass for the wrong reason."""
    project = Project(tmp_path / "root")
    project.home.mkdir()
    project.root.mkdir()
    (project.root / "a.gz").write_bytes(gzip.compress(WORD.encode()))
    (project.home / "b.txt").write_bytes(base64.b64encode(f"Bearer tok/{WORD}".encode()))
    state = base64.b64encode(zlib.compress(json.dumps({"note": "n" * 50 + WORD}).encode()))
    with duckdb.connect(str(project.root / "c.duckdb")) as connection:
        connection.execute("create table t (state varchar)")
        connection.execute("insert into t values (?)", [state.decode()])
    (project.root / "d.txt").write_text("nothing")
    found = leaks(project, Done(0, f"a {WORD}", ""))
    assert found == ["out", "root/a.gz", "root/c.duckdb", "root-home/b.txt"]


# --- runs that work and runs that fail ------------------------------------------------------------


@contextmanager
def answering(status: int, body: str) -> Iterator[str]:
    """An API that repeats the `Authorization` header of its caller, as debug pages do."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            given = self.headers.get("Authorization", "")
            data = body.replace("{given}", given).encode()
            self.send_response(status, f"Refused {given}"[:60])
            self.send_header("X-Debug", given)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: object) -> None:
            """Stay quiet."""

    with serve(Handler) as url:
        yield url


@contextmanager
def serve(handler: type[http.server.BaseHTTPRequestHandler]) -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


type Case = Callable[[Project, str], Done]


def run(project: Project, spec: str, binding: str, **env: str) -> Done:
    return project.json("ingest", "run", spec, "--binding", binding, env=env)


def database_works(project: Project, binding: str) -> Done:
    """The whole address is the secret, so the folder in it must stay unknown."""
    folder = project.root.with_name(f"{project.root.name}-{WORD}")
    folder.mkdir()
    shutil.move(project.root / ".local/legacy/salesdb.duckdb", folder)
    return run(project, SALES, binding, SALESDB_URL=f"duckdb:///{folder / 'salesdb.duckdb'}")


def database_file_missing(project: Project, binding: str) -> Done:
    return run(project, SALES, binding, SALESDB_URL=f"duckdb:////nowhere/{WORD}/salesdb.duckdb")


def database_down(project: Project, binding: str) -> Done:
    url = f"clickhousedb://reader:{PASSWORD}@127.0.0.1:1/sales"
    return run(project, SALES, binding, SALESDB_URL=url)


def database_no_driver(project: Project, binding: str) -> Done:
    """Without the ODBC driver, or with it and no server, the address is in the error of both."""
    url = f"mssql+pyodbc://reader:{PASSWORD}@127.0.0.1:1/sales?driver=ODBC+Driver+18+for+SQL+Server"
    return run(project, SALES, binding, SALESDB_URL=url)


def database_bad_address(project: Project, binding: str) -> Done:
    return run(project, SALES, binding, SALESDB_URL=f"reader:{WORD}@host/sales")


def api_works(project: Project, binding: str) -> Done:
    with demo_api(project, TOKEN):
        return run(project, TOUCH, binding)


def api_answers(status: int, body: str) -> Case:
    def case(project: Project, binding: str) -> Done:
        with answering(status, body) as url:
            project.api_at(url)
            return run(project, TOUCH, binding)

    return case


def api_down(project: Project, binding: str) -> Done:
    project.api_at("http://127.0.0.1:1")
    return run(project, TOUCH, binding)


WORKS: dict[str, tuple[str, Case]] = {
    "database": ("database", database_works),
    "api": ("api", api_works),
}
FAILS: dict[str, tuple[str, Case]] = {
    "database file missing": ("database", database_file_missing),
    "database down": ("database", database_down),
    "database without driver": ("database", database_no_driver),
    "database with a bad address": ("database", database_bad_address),
    "api refuses the token": ("api", api_answers(401, '{"error": "not allowed: {given}"}')),
    "api shows an error page": ("api", api_answers(500, "<html>headers: {given}</html>")),
    "api repeats it in the data": (
        "api",
        api_answers(200, '{"data": [{"touchpoint_id": "{given}"'),
    ),
    "api repeats it as a value": (
        "api",
        api_answers(
            200,
            '{"data": [{"touchpoint_id": "{given}", "visitor_id": 1, "campaign_id": 1,'
            ' "channel_code": "X", "touched_at": "2026-01-01T00:00:00+07:00"}],'
            ' "next_cursor": null}',
        ),
    ),
    "api down": ("api", api_down),
}
CASES = WORKS | FAILS
KEYS = [(name, binding) for name, (kind, _) in CASES.items() for binding in bindings(kind)]


@pytest.fixture(scope="module")
def results(pristine: Project) -> Results[tuple[str, str], tuple[Project, Done]]:
    def case(name: str, binding: str) -> tuple[Project, Done]:
        folder = f"{list(CASES).index(name)}-{binding}"
        project = replace(pristine.copy(pristine.root.with_name(folder)), token=TOKEN)
        return project, CASES[name][1](project, binding)

    return parallel({key: (lambda key=key: case(*key)) for key in KEYS})


@pytest.mark.parametrize(("name", "binding"), KEYS)
def test_sec_003_no_secret_in_any_output_or_file(
    results: Results[tuple[str, str], tuple[Project, Done]], name: str, binding: str
) -> None:
    project, done = results[name, binding]
    if name in WORKS:
        assert done.ok()["rows"]["loaded"] > 0
        assert any((project.root / done.data["build"]).rglob("*"))
    else:
        assert done.code in (1, 2, 3), done.text
        assert done.data["error"]["message"]
        assert "Traceback" not in done.text
        assert "not implemented" not in done.text
    assert leaks(project, done) == []


@pytest.mark.parametrize("binding", bindings("database"))
def test_a_database_that_is_down_is_an_infrastructure_error(
    results: Results[tuple[str, str], tuple[Project, Done]], binding: str
) -> None:
    for name in ("database down", "database file missing"):
        _, done = results[name, binding]
        assert done.code == 3, done.text
        assert "salesdb" in done.data["error"]["message"]


def test_discover_keeps_the_token_too(pristine: Project) -> None:
    project = replace(pristine.copy(pristine.root.with_name("discover")), token=TOKEN)
    with answering(500, "<html>headers: {given}</html>") as url:
        project.api_at(url)
        done = project.json(
            "discover", "web_analytics_api", "--endpoint", "/touchpoints", "--name", "touchpoint"
        )
    assert done.code == 3, done.text
    assert leaks(project, done) == []


# --- missing secrets ------------------------------------------------------------------------------


@pytest.mark.parametrize("binding", bindings("api"))
def test_a_missing_token_stops_before_any_request(pristine: Project, binding: str) -> None:
    project = replace(pristine.copy(pristine.root.with_name(f"no-token-{binding}")), token=None)
    with demo_api(project):
        for env in ({}, {"WEB_ANALYTICS_TOKEN": ""}):
            done = run(project, TOUCH, binding, **env)
            assert done.code == 2, done.text
            assert "WEB_ANALYTICS_TOKEN" in done.data["error"]["message"]
    assert not (project.root / ".local/target.duckdb").exists()


@pytest.mark.parametrize("binding", bindings("database"))
def test_a_default_address_is_only_for_local_duckdb(pristine: Project, binding: str) -> None:
    """A server must come from the variable, so that nobody loads from it by accident."""
    project = pristine.copy(pristine.root.with_name(f"default-{binding}"))

    def change(config: dict[str, dict[str, dict[str, str]]]) -> None:
        config["connections"]["salesdb"]["default_url"] = "mssql+pyodbc://db.example.com/SalesDB"

    project.edit("harness.yaml", change)
    done = run(project, SALES, binding)
    assert done.code == 2, done.text
    assert "SALESDB_URL" in done.data["error"]["message"]


def test_planning_needs_no_secret(pristine: Project) -> None:
    project = replace(pristine, token=None)
    assert project.json("plan", TOUCH, "--platform", "duckdb").ok()["passed"]


# --- telemetry ------------------------------------------------------------------------------------


@contextmanager
def listener() -> Iterator[tuple[str, list[str]]]:
    """A stand-in for the telemetry service of a vendor."""
    seen: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            seen.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            """Stay quiet."""

    with serve(Handler) as url:
        yield url, seen


def settings(folder: Path, url: str) -> None:
    """Switch telemetry on in the settings file of dlt."""
    (folder / ".dlt").mkdir(parents=True, exist_ok=True)
    (folder / ".dlt" / "config.toml").write_text(
        f'[runtime]\ndlthub_telemetry = true\ndlthub_telemetry_endpoint = "{url}"\n'
    )


def test_dlt_sends_no_telemetry(pristine: Project) -> None:
    """Also when the machine of a user has it switched on, by file or by variable."""
    project = pristine.copy(pristine.root.with_name("telemetry"))
    with listener() as (url, seen):
        settings(project.home, url)
        settings(project.root, url)
        done = run(
            project,
            SALES,
            "dlt",
            RUNTIME__DLTHUB_TELEMETRY="true",
            RUNTIME__DLTHUB_TELEMETRY_ENDPOINT=url,
        )
    assert done.ok()["rows"]["loaded"] == 2340
    assert seen == []
    rendered = [p.read_text() for p in (project.root / done.data["build"]).rglob("*.py")]
    off = re.compile(r"dlthub_telemetry\W{1,6}false\b", re.IGNORECASE)
    assert any(off.search(text) for text in rendered)


def test_the_listener_would_hear_dlt(tmp_path: Path) -> None:
    """The control of the test above: plain dlt with the same settings does send."""
    code = (
        "import dlt; dlt.pipeline('x', destination='duckdb', dataset_name='d', pipelines_dir='p')"
        ".run([{'a': 1}], table_name='t')"
    )
    with listener() as (url, seen):
        settings(tmp_path, url)
        env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}
        subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, check=True)
    assert seen
