"""The T-SQL of the estate gives the golden answers on a real SQL Server 2019.

The golden files come from Python code that never saw this SQL, so two independent calculations
have to agree. The tests that need SQL Server are skipped when Docker does not answer or the image
of `demo/images.lock` was not pulled: pulling it would need the network.

Assumptions on `estate.load_sqlserver.SqlServer`:
- `start(root, port)` starts a container that belongs to `root`; port 0 takes a free one
- `root` holds `inventory/`, where `load` finds the table and object definitions
- `call` returns the rows of the result without a header; `NULL` is None
- `at(root).stop()` also removes a container whose start failed halfway
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import re
import shutil
import subprocess
from collections.abc import Iterator, Sequence
from decimal import Decimal
from typing import Any

import pytest
from estate_support import ALL_CASES, GOLDEN, ROOT, built, differences
from ruamel.yaml import YAML

from estate.catalog import REPORTS
from estate.expected import oracle
from estate.load_sqlserver import SqlServer

IMAGE = "mcr.microsoft.com/mssql/server"


def locked_image() -> str:
    text = (ROOT / "demo" / "images.lock").read_text(encoding="utf-8")
    (digest,) = re.findall(rf"^[^#\n]*{re.escape(IMAGE)}.*(sha256:[0-9a-f]{{64}})", text, re.M)
    return f"{IMAGE}@{digest}"


def missing() -> str | None:
    """Why SQL Server cannot run here."""
    if shutil.which("docker") is None:
        return "Docker is not installed"
    try:
        commands = (["docker", "info"], ["docker", "compose", "version"])
        if any(subprocess.run(c, capture_output=True, timeout=20).returncode for c in commands):
            return "Docker does not answer"
        image = ["docker", "image", "inspect", locked_image()]
        if subprocess.run(image, capture_output=True, timeout=20).returncode:
            return f"the image is not pulled: docker pull {locked_image()}"
    except subprocess.TimeoutExpired:
        return "Docker does not answer"
    return None


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SqlServer]:
    if reason := missing():
        # The CI job `legacy-live` sets it: there a skip would hide that live was never run.
        if os.environ.get("HARNESS_REQUIRE_SQLSERVER") == "1":
            pytest.fail(f"HARNESS_REQUIRE_SQLSERVER=1, but SQL Server cannot run: {reason}")
        pytest.skip(reason)
    root = tmp_path_factory.mktemp("sqlserver")
    shutil.copytree(ROOT / "inventory", root / "inventory")
    try:
        started = SqlServer.start(root, port=0)
        started.load(built())
        yield started
    finally:
        SqlServer.at(root).stop()


# --- helpers ------------------------------------------------------------------------------------


def literal(value: object) -> str:
    if isinstance(value, int):
        return str(value)
    text = value.isoformat() if isinstance(value, dt.date) else str(value)
    return f"'{text}'"


def statement(report_id: str, case_name: str) -> str:
    """What a user typed to get the data of a case."""
    report = REPORTS[report_id]
    case = report.case(case_name)
    if report.kind == "procedure":
        given = ", ".join(f"@{name} = {literal(v)}" for name, v in case.parameters.items())
        return f"EXEC dbo.{report.object} {given}"
    assert case.rows is not None
    bounds = f"{literal(case.rows.low)} AND {literal(case.rows.high)}"
    return f"SELECT * FROM dbo.{report.object} WHERE {case.rows.column} BETWEEN {bounds}"  # noqa: S608


def typed(rows: Sequence[Sequence[str | None]], like: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """Texts as the types that the answer has in each column."""
    samples = [next((v for v in column if v is not None), "") for column in zip(*like, strict=True)]

    def convert(text: str | None, sample: object) -> object:
        if text is None or text == "":
            return None
        if isinstance(sample, dt.datetime):
            return dt.datetime.fromisoformat(text)
        if isinstance(sample, dt.date):
            return dt.date.fromisoformat(text)
        return Decimal(text) if isinstance(sample, int | Decimal) else text

    return [[convert(t, s) for t, s in zip(row, samples, strict=True)] for row in rows]


# --- answers ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("report_id", "case"), ALL_CASES)
def test_sql_server_gives_the_golden_answer(server: SqlServer, report_id: str, case: str) -> None:
    with (GOLDEN / report_id / f"{case}.oracle.csv").open(encoding="utf-8", newline="") as file:
        _, *golden = csv.reader(file)
    like = oracle(built(), report_id, case).rows
    expected = typed(golden, like)
    found = typed(server.call(REPORTS[report_id].database, statement(report_id, case)), like)
    if REPORTS[report_id].kind == "view":  # a view has no order
        expected.sort()
        found.sort()
    assert differences(found, expected) == []


def test_region_has_no_padding_left(server: SqlServer) -> None:
    """The text output above hides trailing spaces, so let the server count them."""
    sql = "SELECT COUNT(*) FROM dbo.vw_ExportMonthlyRevenue WHERE DATALENGTH(Region) <> LEN(Region)"
    assert server.call("SalesDB", sql) == [["0"]]


@pytest.mark.parametrize("on", ["2026-01-01", "2026-02-28", "2026-06-01", "2026-06-30"])
def test_the_etl_procedure_writes_the_generated_subscriber_daily(
    server: SqlServer, on: str
) -> None:
    columns = (
        "SnapshotDate, SubscriberID, SubscriptionType, IsActive, LastRechargeDate, ChurnReason"
    )
    where = f"WHERE SnapshotDate = '{on}'"
    source = built().rows("BssDB", "SubscriberDaily")
    expected = [tuple(row.values()) for row in source if row["SnapshotDate"].isoformat() == on]
    expected.sort(key=lambda row: row[1])
    others = len(source) - len(expected)
    server.call("BssDB", f"DELETE FROM dbo.SubscriberDaily {where}")  # noqa: S608
    for _ in range(2):  # the second run replaces the day and adds nothing
        server.call("BssDB", f"EXEC dbo.usp_LoadSubscriberDaily @SnapshotDate = '{on}'")
        sql = f"SELECT {columns} FROM dbo.SubscriberDaily {where} ORDER BY SubscriberID"  # noqa: S608
        assert differences(server.call("BssDB", sql), expected) == []
    rest = f"SELECT COUNT(*) FROM dbo.SubscriberDaily WHERE SnapshotDate <> '{on}'"  # noqa: S608
    assert server.call("BssDB", rest) == [[str(others)]]


@pytest.mark.parametrize(
    ("database", "sql"),
    [
        ("SalesDB", "SELECT * FROM dbo.vw_ExportMonthlyRevenue_OLD"),
        ("SalesDB", "EXEC dbo.usp_ExportCustomerList_2019"),
        ("BssDB", "SELECT * FROM dbo.vw_ExportPlanMix_TEST"),
        ("MktDB", "EXEC dbo.usp_ExportEmailStats_2018"),
    ],
)
def test_unused_objects_still_run(server: SqlServer, database: str, sql: str) -> None:
    assert server.call(database, sql)


# --- compose file, without Docker ---------------------------------------------------------------


def service() -> dict[str, Any]:
    text = (ROOT / "demo" / "docker-compose.yml").read_text(encoding="utf-8")
    services = YAML(typ="safe").load(text)["services"]
    assert list(services) == ["sqlserver"], "other services belong to later problems"
    found: dict[str, Any] = services["sqlserver"]
    return found


def test_compose_uses_the_image_of_the_lock_file() -> None:
    assert service()["image"] == locked_image()
    assert service()["profiles"] == ["legacy"]


def test_compose_opens_ports_on_this_machine_only() -> None:
    assert service()["ports"]
    assert all(str(port).startswith("127.0.0.1:") for port in service()["ports"])


def test_compose_holds_no_password() -> None:
    secrets = {k: v for k, v in service()["environment"].items() if "PASSWORD" in k}
    assert secrets
    assert all(re.match(r"\$\{\w+(:\?|\})", value) for value in secrets.values())
