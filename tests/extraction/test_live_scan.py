"""Scan and extract on a real SQL Server 2019 (SPEC 6.1, 6.3).

Solved when (legacy-sql-extraction): the same inventory and the same bundles, whether the
definitions come from scripts or from the server. Skipped without Docker or without the image.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_support import ROOT, built
from estate_table import REPORT_OBJECTS
from extraction_cli import harness, load, migration, scaffolded, scan
from live_support import SqlcmdConnector
from test_sqlserver import missing

import harness.cli_inventory as cli_inventory
from estate.load_sqlserver import SqlServer

# What only the server or only the CSV files know.
USAGE = {"recommendation", "reason", "executions_180d", "last_executed_on", "last_executed_by"}
DATABASES = ("SalesDB", "BssDB", "MktDB")
# The server cannot describe a procedure that reads its own temp table.
NOT_DESCRIBED = {"RET-002", "RET-003", "TEL-002"}

# What docs/en/extractors.md tells a DBA to grant. Nothing here can write.
READER = """
create login harness_reader with password = 'Aa1-only-for-tests';
grant view server state to harness_reader;
grant view any definition to harness_reader;
grant connect any database to harness_reader;"""
READER_JOBS = """
create user harness_reader for login harness_reader;
grant select on dbo.sysjobs to harness_reader;
grant select on dbo.sysjobsteps to harness_reader;
grant select on dbo.sysjobschedules to harness_reader;
grant select on dbo.sysschedules to harness_reader;"""
# A login that may open two databases and read the code of one.
WEAK = "create login harness_weak with password = 'Aa1-only-for-tests';"


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SqlServer]:
    if reason := missing():
        # The CI job `legacy-live` sets it: there a skip would hide that live was never run.
        if os.environ.get("HARNESS_REQUIRE_SQLSERVER") == "1":
            pytest.fail(f"HARNESS_REQUIRE_SQLSERVER=1, but SQL Server cannot run: {reason}")
        pytest.skip(reason)
    root = tmp_path_factory.mktemp("live")
    shutil.copytree(ROOT / "inventory", root / "inventory")
    try:
        started = SqlServer.start(root, port=0)
        started.load(built())
        started.call("master", READER + WEAK)
        started.call("msdb", READER_JOBS)
        for database in ("SalesDB", "BssDB"):
            started.call(database, "create user harness_weak for login harness_weak;")
        started.call("SalesDB", "grant view definition to harness_weak;")
        yield started
    finally:
        SqlServer.at(root).stop()


@pytest.fixture(scope="module")
def offline(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The demo project, planned from scripts. Read only."""
    return scaffolded(tmp_path_factory.mktemp("offline") / "project")


@pytest.fixture
def project(offline: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(offline, tmp_path / "project"))


def connect(
    monkeypatch: pytest.MonkeyPatch, server: SqlServer, login: str | None
) -> SqlcmdConnector:
    """Let the commands use the container for every connection."""
    connector = SqlcmdConnector(server, login)
    monkeypatch.setattr(cli_inventory, "open_server", lambda *_: connector)
    return connector


def without(entry: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: value for key, value in entry.items() if key not in keys}


def test_a_read_only_login_finds_the_same_objects(
    server: SqlServer, project: Path, offline: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripts = load(offline / "inventory" / "inventory.yaml")
    connect(monkeypatch, server, "harness_reader")
    found = scan(project, "--connection", "salesdb")
    live = load(project / "inventory" / "inventory.yaml")
    assert live["source"] == {"kind": "sqlserver", "mode": "live", "connection": "salesdb"}
    expected = {item["object"]: without(item, *USAGE) for item in scripts["objects"]}
    assert {name: without(item, *USAGE) for name, item in found.items()} == expected
    # Only the notice about counts: nothing was out of reach.
    assert len(live["warnings"]) == 1, live["warnings"]
    assert "Counts are estimates" in live["warnings"][0]


def test_no_trace_of_a_run_is_unknown_and_never_retires_an_object(
    server: SqlServer, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect(monkeypatch, server, "harness_reader")
    found = scan(project, "--connection", "salesdb")
    old = found["SalesDB.dbo.usp_ExportCustomerList_2019"]
    assert old["executions_180d"] is None
    assert not [name for name, item in found.items() if item["recommendation"] == "retire"]


def test_runs_come_from_the_cache_and_from_the_query_store(
    server: SqlServer, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(2):
        server.call("SalesDB", "select top 1 * from dbo.vw_ExportMonthlyRevenue")
    server.call("BssDB", "exec dbo.usp_ExportChurn '2026-03-31'")

    def runs() -> tuple[Any, Any]:
        connect(monkeypatch, server, "harness_reader")
        found = scan(project, "--connection", "salesdb")
        names = ("SalesDB.dbo.vw_ExportMonthlyRevenue", "BssDB.dbo.usp_ExportChurn")
        return tuple(found[name]["executions_180d"] for name in names)  # type: ignore[return-value]

    before = runs()
    assert before[0] >= 2
    assert before[1] >= 1
    for database in DATABASES:
        server.call(database, "exec sys.sp_query_store_flush_db")
    server.call("master", "dbcc freeproccache with no_infomsgs")
    assert runs() == before, "the Query Store still knows the runs"


@pytest.mark.parametrize(
    ("login", "by_server"),
    [
        # To describe a query, the server wants the right to run it.
        ("harness_reader", set()),
        (None, set(REPORT_OBJECTS) - NOT_DESCRIBED),
    ],
)
def test_bundles_from_the_server_equal_bundles_from_scripts(
    server: SqlServer,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    login: str | None,
    by_server: set[str],
) -> None:
    connector = connect(monkeypatch, server, login)
    described = set()
    for report in REPORT_OBJECTS:
        folder = migration(project, report) / "legacy"
        harness(project, "extract", report)
        scripts = {file.name: file.read_bytes() for file in folder.glob("*.sql")}
        one = load(folder / "bundle.yaml")
        harness(project, "extract", report, "--connection", one["object"]["server_hint"])
        two = load(folder / "bundle.yaml")
        assert {file.name: file.read_bytes() for file in folder.glob("*.sql")} == scripts
        assert two["object"].pop("created") <= two["object"].pop("modified")
        for left, right in zip(one["result_sets"], two["result_sets"], strict=True):
            # The server is the judge of the types that were inferred from the scripts.
            assert left["columns"] == right["columns"], report
            if right.pop("source") == "described":
                described.add(report)
            del left["source"]
        ignored = ("distribution_hints", "extracted_at")
        assert without(one, *ignored) == without(two, *ignored), report
    assert described == by_server
    assert all(sql.lstrip().lower().startswith("select") for sql in connector.queries)


def test_a_weak_login_gets_a_part_and_is_told_what_is_missing(
    server: SqlServer, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect(monkeypatch, server, "harness_weak")
    found = scan(project, "--connection", "salesdb")
    assert {name.partition(".")[0] for name in found} == {"SalesDB"}
    warnings = "\n".join(load(project / "inventory" / "inventory.yaml")["warnings"])
    for text in (
        "cannot open the database `MktDB`",
        "no VIEW DEFINITION in `BssDB`",
        "SQL Agent jobs could not be read",
        "Procedure statistics could not be read",
        "Query statistics could not be read",
        "The Query Store of `SalesDB` could not be read",
    ):
        assert text in warnings
    assert all(item["executions_180d"] is None for item in found.values())
