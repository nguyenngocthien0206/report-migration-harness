"""A server that refuses some questions: the scan goes on and says what is missing (SPEC 6.1)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from extraction_cli import harness, load, new_project, scan

import harness.cli_inventory as cli_inventory
from harness.core.sql.tsql.facts import ResultSet
from harness.errors import InfrastructureError
from harness.extractors.sqlserver_object.extractor import SqlServerExtractor
from harness.interfaces import ExtractorContext, QueryResult

DAY = datetime(2026, 12, 1, 8, 30)
VIEW = "CREATE VIEW dbo.vw_Sales AS\r\nSELECT ID, Total FROM dbo.Sales"
LOAD = "CREATE PROCEDURE dbo.usp_Load AS\nINSERT INTO dbo.Sales SELECT ID, Total FROM dbo.Raw"
# Part of a query -> its rows. The order matters: the first match answers.
ANSWERS: dict[str, list[tuple[Any, ...]]] = {
    "from sys.databases": [("Big DB", 1), ("Closed", 0)],
    "has_perms_by_name": [(1,)],
    "sys.sql_modules": [
        ("dbo", "fn_Clr", "FS", DAY, DAY, None),
        ("dbo", "usp_Load", "P", DAY, DAY, LOAD),
        ("dbo", "usp_Secret", "P", DAY, DAY, None),
        ("dbo", "vw_Sales", "V", DAY, DAY, VIEW),
    ],
    ".sys.columns": [
        ("dbo", "Raw", "ID", "int", 4, 10, 0, False),
        ("dbo", "Raw", "Total", "decimal", 9, 18, 2, True),
        ("dbo", "Sales", "ID", "int", 4, 10, 0, False),
        ("dbo", "Sales", "Total", "decimal", 9, 18, 2, True),
    ],
    "'TR', 'SN'": [("dbo", "tr_Sales", "TR"), ("dbo", "Orders", "SN")],
    "sqlserver_start_time": [(DAY,)],
    "dm_exec_procedure_stats": [("Big DB", "dbo", "usp_Load", 5, DAY)],
    "dm_exec_query_stats": [("Big DB", "select * from dbo.vw_Sales", 3, DAY)],
    "query_store_runtime_stats": [
        ("dbo", "usp_Load", None, 7, DAY),
        ("dbo", "usp_Load", None, 6, DAY),
        (None, None, "select Total from [dbo].[vw_Sales] where ID = 1", 2, DAY),
    ],
    "msdb.dbo.sysjobs": [
        ("Night", "Load", "Big DB", "exec dbo.usp_Load", 1, None),
        ("Other", "Shell", "Big DB", None, 1, "daily"),
    ],
    "dm_exec_describe_first_result_set": [
        ("ID", "int", False),
        ("Total", "numeric(18,2)", True),
    ],
}
# Question -> what the warning says about it.
OPTIONAL = {
    "has_perms_by_name": "Permissions in `Big DB`",
    ".sys.columns": "Tables of `Big DB`",
    "'TR', 'SN'": "Triggers and synonyms of `Big DB`",
    "sqlserver_start_time": "The start time of the server",
    "dm_exec_procedure_stats": "Procedure statistics",
    "dm_exec_query_stats": "Query statistics",
    "query_store_runtime_stats": "The Query Store of `Big DB`",
    "msdb.dbo.sysjobs": "SQL Agent jobs",
}


class Server:
    """Answers from the table above and refuses what the test names."""

    name, layer, version = "fake", "connectors", "0"
    dialect, read_only = "tsql", True

    def __init__(self, *refused: str, **other: list[tuple[Any, ...]]) -> None:
        self.refused = refused
        self.answers = ANSWERS | other

    def query(
        self, sql: str, params: Mapping[str, Any] | None = None, *, max_rows: int
    ) -> QueryResult:
        part = next(part for part in self.answers if part in sql)
        if part in self.refused:
            raise InfrastructureError("The SELECT permission was denied.")
        return QueryResult((), tuple(self.answers[part]), False)

    def close(self) -> None:
        """Nothing is open."""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return new_project(tmp_path / "project", estate=False)


def look(
    project: Path, monkeypatch: pytest.MonkeyPatch, server: Server
) -> tuple[dict[str, Any], str]:
    monkeypatch.setattr(cli_inventory, "open_server", lambda *_: server)
    found = scan(project, "--connection", "salesdb")
    return found, "\n".join(load(project / "inventory" / "inventory.yaml")["warnings"])


def test_everything_is_read(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found, warnings = look(project, monkeypatch, Server())
    load_, view = found["Big DB.dbo.usp_Load"], found["Big DB.dbo.vw_Sales"]
    assert set(found) == {"Big DB.dbo.usp_Load", "Big DB.dbo.vw_Sales"}
    # The cache and the Query Store count the same runs, so the larger number counts.
    assert (load_["role"], load_["executions_180d"], load_["last_executed_on"]) == (
        "etl", 7, "2026-12-01",
    )  # fmt: skip
    assert load_["jobs"] == [{"job": "Night", "step": "Load", "schedule": None, "enabled": True}]
    assert (view["role"], view["executions_180d"]) == ("export", 3)
    assert view["upstream_chain"] == ["Big DB.dbo.usp_Load"]
    assert "cannot open the database `Closed`" in warnings
    assert "`Big DB.dbo.fn_Clr` has no readable definition (CLR code)" in warnings
    assert "`Big DB.dbo.usp_Secret` has no readable definition (encrypted" in warnings
    assert "since 2026-12-01" in warnings
    assert "The trigger `Big DB.dbo.tr_Sales` is not read." in warnings
    assert "The synonym `Big DB.dbo.Orders` is not read." in warnings


@pytest.mark.parametrize(("question", "what"), OPTIONAL.items())
def test_a_refused_question_is_a_warning(
    project: Path, monkeypatch: pytest.MonkeyPatch, question: str, what: str
) -> None:
    found, warnings = look(project, monkeypatch, Server(question))
    assert f"{what} could not be read: The SELECT permission was denied." in warnings
    assert set(found) == {"Big DB.dbo.usp_Load", "Big DB.dbo.vw_Sales"}
    if question == ".sys.columns":
        assert found["Big DB.dbo.vw_Sales"]["needs_human_review"], "the types are not known"


def test_without_any_usage_nothing_is_retired(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    found, _ = look(project, monkeypatch, Server(*OPTIONAL))
    assert {item["executions_180d"] for item in found.values()} == {None}
    assert "retire" not in {item["recommendation"] for item in found.values()}


def test_types_from_the_server_settle_what_the_text_leaves_open() -> None:
    """The text alone gives no type for a CLR function, so a person has to look."""
    view = ("dbo", "vw_Sales", "V", DAY, DAY, f"{VIEW.replace('Total', 'dbo.fn_Clr(Total) Total')}")
    modules = {"sys.sql_modules": [view]}

    def reviewed(server: Server) -> tuple[list[str], list[ResultSet]]:
        extractor = SqlServerExtractor(ExtractorContext(Path(), "salesdb", server))
        facts = extractor._facts("Big DB.dbo.vw_Sales")
        return extractor.review("Big DB.dbo.vw_Sales"), list(facts.result_sets)

    reasons, (result,) = reviewed(Server("dm_exec_describe_first_result_set", **modules))
    assert "No type found for: Total." in reasons
    assert (result.source, result.columns[1].type) == ("inferred", "unknown")
    reasons, (result,) = reviewed(Server(**modules))
    assert "No type found for: Total." not in reasons
    assert result.source == "described"
    assert [(c.name, c.type, c.nullable) for c in result.columns] == [
        ("ID", "int", False),
        ("Total", "decimal(18,2)", True),
    ]


def test_no_view_definition_is_a_warning(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, warnings = look(project, monkeypatch, Server(has_perms_by_name=[(0,)]))
    assert "no VIEW DEFINITION in `Big DB`" in warnings


@pytest.mark.parametrize(
    ("server", "text"),
    [
        (Server("from sys.databases"), "permission was denied"),
        (Server("sys.sql_modules", ".sys.columns"), "VIEW DEFINITION"),
        (Server(**{"from sys.databases": []}), "VIEW DEFINITION"),
    ],
)
def test_a_scan_that_finds_nothing_fails_and_writes_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch, server: Server, text: str
) -> None:
    monkeypatch.setattr(cli_inventory, "open_server", lambda *_: server)
    message = harness(
        project, "inventory", "scan", "--source", "sqlserver", "--connection", "salesdb", code=3
    )
    assert text in message
    assert not (project / "inventory").exists()


def test_a_connection_without_an_address_names_the_variable(project: Path) -> None:
    arguments = ("inventory", "scan", "--source", "sqlserver", "--connection")
    assert "SALESDB_URL" in harness(project, *arguments, "salesdb", code=2)
    assert "salesdb" in harness(project, *arguments, "nowhere", code=2), "it lists the known ones"
