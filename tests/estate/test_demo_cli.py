"""`harness demo setup|reset|mutate` as a user runs it, on a copy of the project.

Solved when (legacy-estate): `harness demo setup` takes under 30 seconds without Docker images to
pull. Measured here without Docker; the time with SQL Server is in the log of the problem.

One setup serves most tests: the fixture `story` runs setup, mutate, mutate --gap, mutate --drift
and reset in this order, and records what was there after each step.
"""

from __future__ import annotations

import contextlib
import csv
import datetime as dt
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import duckdb
import pytest
from estate_support import ROOT, built, readme_tables

type Run = Callable[..., subprocess.CompletedProcess[str]]

READ = ["SalesOrder", "SalesOrderLine", "SubscriberDaily", "AdSpendDaily", "Touchpoint"]
FOREIGN = {
    ".local/notes.txt": "mine",
    ".local/legacy/mine.duckdb": "mine too",
    ".local/drops/adspend/mine.csv": "a,b\n1,2\n",
}


def new_project(folder: Path) -> Path:
    ignore = shutil.ignore_patterns("__pycache__")
    for name in ("demo", "inventory"):
        shutil.copytree(ROOT / name, folder / name, ignore=ignore)
    return folder


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


# --- what is there after a step -----------------------------------------------------------------


@dataclass
class Table:
    columns: dict[str, str]
    count: int
    rows: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Step:
    """A finished command and the state it left behind."""

    result: subprocess.CompletedProcess[str]
    seconds: float
    tables: dict[str, Table]
    files: dict[str, bytes]
    api: list[dict[str, Any]] | None
    """Touchpoints of the API, or None when nothing answers."""

    def output(self) -> dict[str, Any]:
        assert self.result.returncode == 0, self.result.stderr
        data: dict[str, Any] = json.loads(self.result.stdout)
        return data

    def rows(self, table: str, key: str) -> dict[Any, dict[str, Any]]:
        assert self.result.returncode == 0, self.result.stderr
        return {row[key]: row for row in self.tables[table].rows}


def read_tables(root: Path) -> dict[str, Table]:
    found = {}
    for path in sorted((root / ".local" / "legacy").glob("*.duckdb")):
        if path.name == "mine.duckdb":
            continue
        with duckdb.connect(str(path), read_only=True) as connection:
            names = connection.execute(
                "select table_schema, table_name from information_schema.tables"
            ).fetchall()
            for schema, name in names:
                full = f'"{schema}"."{name}"'
                described = connection.execute(f"describe {full}").fetchall()
                columns = {str(row[0]): str(row[1]) for row in described}
                counted = connection.execute(f"select count(*) from {full}").fetchall()  # noqa: S608
                table = Table(columns, counted[0][0])
                if name in READ:
                    rows = connection.execute(f"select * from {full}").fetchall()  # noqa: S608
                    table.rows = [dict(zip(columns, row, strict=True)) for row in rows]
                found[name] = table
    return found


def request(port: int, token: str, **query: Any) -> tuple[int, dict[str, Any]]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        headers = {"Authorization": f"Bearer {token}"}
        connection.request("GET", f"/touchpoints?{urlencode(query)}", headers=headers)
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def read_api(root: Path, port: int) -> list[dict[str, Any]] | None:
    """Every touchpoint. The token is in the only file of `.local/` with `token` in its name."""
    tokens = list((root / ".local").rglob("*token*"))
    if not tokens:
        return None
    (file,) = tokens
    token = file.read_text(encoding="utf-8").strip()
    found: list[dict[str, Any]] = []
    query: dict[str, Any] = {"limit": 500}
    try:
        while True:
            status, body = request(port, token, **query)
            assert status == 200, body
            found += body["data"]
            if body["next_cursor"] is None:
                return found
            query["cursor"] = body["next_cursor"]
    except ConnectionRefusedError:
        return None


def answers(port: int) -> bool:
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=2):
        return True
    return False


def local_files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted((root / ".local").rglob("*"))
        if path.is_file()
    }


def clean_up(run_tool: Run, root: Path) -> None:
    """Never leave an API behind, not even when `reset` is broken."""
    run_tool("harness", "demo", "reset", "--root", str(root))
    for entry in Path("/proc").glob("[0-9]*"):
        with contextlib.suppress(OSError):
            # The folder is new and belongs to this test, so only its own processes name it.
            if str(root).encode() in (entry / "cmdline").read_bytes():
                os.kill(int(entry.name), signal.SIGTERM)


# --- the story ----------------------------------------------------------------------------------


@dataclass
class Story:
    port: int
    steps: dict[str, Step]
    listening: bool
    refused: int | None
    still_listening: bool

    def __getitem__(self, name: str) -> Step:
        return self.steps[name]


@pytest.fixture(scope="module")
def story(run_tool: Run, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Story]:
    root = new_project(tmp_path_factory.mktemp("demo_project"))
    for name, text in FOREIGN.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    port = free_port()
    steps = {}

    def step(name: str, *arguments: str) -> None:
        start = time.monotonic()
        result = run_tool("harness", "demo", *arguments, "--root", str(root), "--json")
        seconds = time.monotonic() - start
        steps[name] = Step(
            result, seconds, read_tables(root), local_files(root), read_api(root, port)
        )

    try:
        step("setup", "setup", "--no-docker", "--api-port", str(port))
        listening = answers(port)
        refused = request(port, "wrong")[0] if listening else None
        step("mutate", "mutate")
        step("gap", "mutate", "--gap")
        step("drift", "mutate", "--drift")
        step("reset", "reset")
        yield Story(port, steps, listening, refused, answers(port))
    finally:
        clean_up(run_tool, root)


# --- setup --------------------------------------------------------------------------------------


def test_setup_takes_under_30_seconds(story: Story) -> None:
    assert story["setup"].result.returncode == 0, story["setup"].result.stderr
    assert story["setup"].seconds < 30


def test_setup_without_docker_warns_about_emulated_oracles(story: Story) -> None:
    warnings = story["setup"].output()["warnings"]
    assert any("emulated" in warning for warning in warnings)


def test_setup_creates_three_databases_with_the_rows_of_the_estate(story: Story) -> None:
    databases = [n for n in story["setup"].files if n.endswith(".duckdb") and n not in FOREIGN]
    assert len(databases) == 3
    expected = {table: len(built().rows(*key)) for key in readme_tables() for table in key[1:]}
    assert {name: table.count for name, table in story["setup"].tables.items()} == expected


def test_setup_loads_the_columns_of_the_readme_in_order(story: Story) -> None:
    for (_, table), columns in readme_tables().items():
        assert list(story["setup"].tables[table].columns) == [name for name, _, _ in columns]


@pytest.mark.parametrize("table", ["SalesOrder", "SubscriberDaily"])
def test_setup_loads_values_unchanged(story: Story, table: str) -> None:
    """With the padding of `char(3)`, nulls, cents and milliseconds."""
    database = next(database for database, name in readme_tables() if name == table)
    source = built().rows(database, table)

    def key(row: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(list(row.values())[:2])

    assert sorted(story["setup"].tables[table].rows, key=key) == sorted(source, key=key)


def drops(step: Step) -> dict[str, list[dict[str, str]]]:
    return {
        name: list(csv.DictReader(data.decode("utf-8").splitlines()))
        for name, data in step.files.items()
        if name.startswith(".local/drops/adspend/") and name not in FOREIGN
    }


def test_setup_drops_one_ad_spend_file_per_day(story: Story) -> None:
    assert story["setup"].result.returncode == 0, story["setup"].result.stderr
    found = drops(story["setup"])
    source = built().rows("MktDB", "AdSpendDaily")
    per_day: defaultdict[str, Decimal] = defaultdict(Decimal)
    for row in source:
        per_day[row["SpendDate"].isoformat()] += row["SpendUSD"]
    totals = {}
    for name, rows in found.items():
        (date,) = {row["spend_date"] for row in rows}
        assert date in name
        totals[date] = sum((Decimal(row["spend_usd"]) for row in rows), Decimal())
    assert totals == per_day
    assert sum(map(len, found.values())) == len(source)


def test_setup_starts_the_api_with_every_touchpoint(story: Story) -> None:
    assert story.listening
    assert story.refused == 401
    rows = story["setup"].api
    assert rows is not None
    source = {row["TouchpointID"] for row in built().rows("MktDB", "Touchpoint")}
    assert sorted(row["touchpoint_id"] for row in rows) == sorted(source)


def test_no_secret_is_printed(story: Story) -> None:
    token = next((d for n, d in story["setup"].files.items() if "token" in n), None)
    assert token
    output = story["setup"].result.stdout + story["setup"].result.stderr
    assert token.decode("utf-8").strip() not in output


def test_setup_falls_back_when_docker_is_missing(run_tool: Run, tmp_path: Path) -> None:
    root = new_project(tmp_path / "project")
    (tmp_path / "bin").mkdir()
    port = str(free_port())
    try:
        result = run_tool(
            "harness", "demo", "setup", "--root", str(root), "--api-port", port, "--json",
            env={"PATH": str(tmp_path / "bin")},
        )  # fmt: skip
        assert result.returncode == 0, result.stderr
        assert any("emulated" in text for text in json.loads(result.stdout)["warnings"])
    finally:
        clean_up(run_tool, root)


# --- mutate -------------------------------------------------------------------------------------


def watermark(step: Step) -> dt.datetime:
    """The last `ModifiedAt` that an incremental load has seen."""
    return max(row["ModifiedAt"] for row in step.tables["SalesOrder"].rows)  # type: ignore[no-any-return]


def new_orders(before: Step, after: Step) -> list[dict[str, Any]]:
    old, now = before.rows("SalesOrder", "OrderID"), after.rows("SalesOrder", "OrderID")
    assert old.keys() <= now.keys(), "the legacy system never removes an order"
    return [row for number, row in now.items() if number not in old]


def changed_orders(before: Step, after: Step) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    old, now = before.rows("SalesOrder", "OrderID"), after.rows("SalesOrder", "OrderID")
    return [(row, now[number]) for number, row in old.items() if now[number] != row]


def schemas(step: Step) -> dict[str, dict[str, str]]:
    return {name: table.columns for name, table in step.tables.items()}


def test_mutate_adds_changes_and_soft_deletes_orders(story: Story) -> None:
    before, after = story["setup"], story["mutate"]
    added, changed = new_orders(before, after), changed_orders(before, after)
    assert added
    assert any(now["IsDeleted"] and not old["IsDeleted"] for old, now in changed)
    assert any(now["IsDeleted"] == old["IsDeleted"] for old, now in changed)
    seen = watermark(before)
    assert all(row["ModifiedAt"] > seen for row in [*added, *(now for _, now in changed)])


def test_mutate_adds_a_day_of_ad_spend_as_a_file(story: Story) -> None:
    before, after = story["setup"], story["mutate"]
    assert after.result.returncode == 0, after.result.stderr
    old_files, new_files = drops(before), drops(after)
    added = [row for name in new_files.keys() - old_files.keys() for row in new_files[name]]
    assert added
    assert {name: new_files[name] for name in old_files} == old_files
    last = max(row["SpendDate"] for row in before.tables["AdSpendDaily"].rows)
    assert all(dt.date.fromisoformat(row["spend_date"]) > last for row in added)
    grown = after.tables["AdSpendDaily"].count - before.tables["AdSpendDaily"].count
    assert grown == len(added)


def test_mutate_adds_touchpoints_that_the_running_api_shows(story: Story) -> None:
    before, after = story["setup"], story["mutate"]
    assert after.result.returncode == 0, after.result.stderr
    assert before.api is not None
    assert after.api is not None
    assert after.api[: len(before.api)] == before.api
    added = after.api[len(before.api) :]
    assert added
    seen = max(dt.datetime.fromisoformat(row["touched_at"]) for row in before.api)
    assert all(dt.datetime.fromisoformat(row["touched_at"]) > seen for row in added)
    assert after.tables["Touchpoint"].count == len(after.api)


def test_mutate_alone_keeps_the_schema(story: Story) -> None:
    assert story["mutate"].result.returncode == 0, story["mutate"].result.stderr
    assert schemas(story["mutate"]) == schemas(story["setup"])


def test_gap_adds_orders_that_an_incremental_load_misses(story: Story) -> None:
    before, after = story["mutate"], story["gap"]
    added = new_orders(before, after)
    assert added
    assert all(row["ModifiedAt"] < watermark(before) for row in added)
    assert changed_orders(before, after) == []
    assert schemas(after) == schemas(before)


def test_order_amount_stays_the_sum_of_its_lines_after_mutations(story: Story) -> None:
    """Otherwise RET-001 and RET-002 would disagree for a reason that no legacy system has."""
    step = story["gap"]
    totals: defaultdict[int, Decimal] = defaultdict(Decimal)
    for line in step.tables["SalesOrderLine"].rows:
        totals[line["OrderID"]] += line["LineAmountVND"]
    orders = step.rows("SalesOrder", "OrderID")
    wrong = [number for number, row in orders.items() if totals[number] != row["AmountVND"]]
    assert wrong == []


def test_drift_adds_a_column_and_changes_a_type(story: Story) -> None:
    before, after = story["gap"], story["drift"]
    assert after.result.returncode == 0, after.result.stderr
    old, now = schemas(before), schemas(after)
    added = {(t, c) for t in now for c in now[t].keys() - old[t].keys()}
    retyped = {(t, c) for t in old for c in old[t] if now[t][c] != old[t][c]}
    assert added
    assert retyped
    assert after.rows("SalesOrder", "OrderID").keys() == before.rows("SalesOrder", "OrderID").keys()


# --- reset --------------------------------------------------------------------------------------


def test_reset_removes_what_setup_made_and_leaves_foreign_files(story: Story) -> None:
    step = story["reset"]
    assert step.result.returncode == 0, step.result.stderr
    assert step.files == {name: text.encode() for name, text in FOREIGN.items()}


def test_reset_stops_the_api(story: Story) -> None:
    assert story.listening
    assert not story.still_listening


# --- mistakes -----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def untouched(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return new_project(tmp_path_factory.mktemp("untouched"))


@pytest.mark.parametrize(
    "arguments", [["mutate"], ["mutate", "--drift"], ["mutate", "--gap"], ["reset"]]
)
def test_commands_before_setup_are_usage_errors(
    run_tool: Run, untouched: Path, arguments: list[str]
) -> None:
    result = run_tool("harness", "demo", *arguments, "--root", str(untouched), "--json")
    assert result.returncode == 2
    assert "harness demo setup" in json.loads(result.stdout)["error"]["message"]
    assert "Traceback" not in result.stderr
    assert not (untouched / ".local").exists()


@pytest.mark.parametrize("arguments", [["setup", "--no-docker"], ["mutate"], ["reset"]])
def test_a_project_without_the_demo_is_a_usage_error(
    run_tool: Run, tmp_path: Path, arguments: list[str]
) -> None:
    result = run_tool("harness", "demo", *arguments, "--root", str(tmp_path), "--json")
    assert result.returncode == 2
    assert "demo" in json.loads(result.stdout)["error"]["message"]
    assert "Traceback" not in result.stderr
    assert not list(tmp_path.iterdir())


def test_drift_and_gap_exclude_each_other(run_tool: Run, untouched: Path) -> None:
    result = run_tool("harness", "demo", "mutate", "--drift", "--gap", "--root", str(untouched))
    assert result.returncode == 2
    assert not (untouched / ".local").exists()
