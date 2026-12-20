"""`harness discover`: draft `sys.*` contracts from a database, files or an API (SPEC 13, 30)."""

from __future__ import annotations

import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_project import Project, create, demo_api
from estate_support import ROOT, readme_tables

from estate.sources import DROPS

SYSTEM = "catalog/contracts/system"
TABLES = {
    "customer": 200,
    "inventory_snapshot": 2240,
    "product": 40,
    "sales_order": 2340,
    "sales_order_line": 4945,
    "sales_return": 183,
    "store": 9,
}
# Base T-SQL type of `demo/README.md` -> ODCS logical type (SPEC Appendix B).
LOGICAL = {
    "int": "integer",
    "bigint": "integer",
    "smallint": "integer",
    "tinyint": "integer",
    "bit": "boolean",
    "decimal": "number",
    "char": "string",
    "varchar": "string",
    "nvarchar": "string",
    "date": "date",
    "datetime": "timestamp",
    "datetime2": "timestamp",
}
KEYS = {"SalesOrder": ["OrderID"], "SalesOrderLine": ["OrderID", "LineNumber"]}


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    project = create(tmp_path_factory.mktemp("discover") / "pristine")
    with demo_api(project):
        yield project


@pytest.fixture
def project(pristine: Project, tmp_path: Path) -> Project:
    """A copy that reads the API of the first one."""
    return pristine.copy(tmp_path / "project")


@pytest.fixture(scope="module")
def whole(pristine: Project) -> tuple[Project, dict[str, Any]]:
    """Everything of SalesDB, discovered once. Read only."""
    project = pristine.copy(pristine.root.with_name("whole"))
    return project, project.json("discover", "salesdb", "--domain", "shop").ok()


def contracts(project: Project) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted((project.root / SYSTEM).glob("*.yaml"))}


def columns(project: Project, contract: str) -> dict[str, dict[str, Any]]:
    data = project.read(f"{SYSTEM}/{contract}.odcs.yaml")
    assert data["id"] == contract
    return {item["name"]: item for item in data["schema"][0]["properties"]}


def ids(entries: list[dict[str, Any]]) -> list[str]:
    return sorted(entry["contract"] for entry in entries)


def assert_lint_passes(project: Project) -> None:
    done = project.json("lint")
    assert done.code == 0, done.text
    assert done.data["findings"] == []


# --- databases ------------------------------------------------------------------------------------


def test_discover_drafts_every_table(whole: tuple[Project, dict[str, Any]]) -> None:
    project, data = whole
    assert data["connection"] == "salesdb"
    assert data["existing"] == []
    shown = {entry["contract"]: entry["rows"] for entry in data["written"]}
    assert shown == {f"sys.shop.{name}": rows for name, rows in TABLES.items()}
    for entry in data["written"]:
        assert entry["path"] == f"{SYSTEM}/{entry['contract']}.odcs.yaml"
        assert entry["columns"] == len(columns(project, entry["contract"]))


@pytest.mark.parametrize("table", [table for db, table in readme_tables() if db == "SalesDB"])
def test_a_draft_has_the_names_types_and_nulls_of_the_table(
    whole: tuple[Project, dict[str, Any]], table: str
) -> None:
    name = re.sub(r"(?<!^)(?=[A-Z])", "_", table).lower()
    found = columns(whole[0], f"sys.shop.{name}")
    expected = [
        (column, LOGICAL[kind.partition("(")[0]], not nullable)
        for column, kind, nullable in readme_tables()["SalesDB", table]
    ]
    shown = [(n, c["logicalType"], bool(c.get("required"))) for n, c in found.items()]
    assert shown == expected
    assert all(column["physicalType"] for column in found.values())


@pytest.mark.parametrize("table", list(KEYS))
def test_a_draft_knows_the_primary_key(whole: tuple[Project, dict[str, Any]], table: str) -> None:
    name = re.sub(r"(?<!^)(?=[A-Z])", "_", table).lower()
    found = columns(whole[0], f"sys.shop.{name}")
    assert [n for n, column in found.items() if column.get("primaryKey")] == KEYS[table]


def test_a_draft_claims_nothing_that_nobody_checked(
    whole: tuple[Project, dict[str, Any]],
) -> None:
    """People and agents add meaning later. An invented text would look like knowledge."""
    project, data = whole
    for entry in data["written"]:
        contract = project.read(entry["path"])
        assert contract["status"] == "draft"
        kinds = {p["property"]: p["value"] for p in contract["customProperties"]}
        assert kinds["harness.kind"] == "sys"
        for column in contract["schema"][0]["properties"]:
            assert column["classification"] == "unclassified"
            assert not column.get("description")


def test_drafts_pass_lint(whole: tuple[Project, dict[str, Any]]) -> None:
    assert_lint_passes(whole[0])


def test_the_domain_defaults_to_the_connection(project: Project) -> None:
    data = project.json("discover", "salesdb", "--tables", "Store,Product").ok()
    assert ids(data["written"]) == ["sys.salesdb.product", "sys.salesdb.store"]


def test_schema_chooses_the_tables(project: Project) -> None:
    project.sql("create schema other", "create table other.Extra (ID integer primary key)")
    data = project.json("discover", "salesdb", "--domain", "shop", "--schema", "other").ok()
    assert ids(data["written"]) == ["sys.shop.extra"]


def test_from_lineage_takes_what_the_report_reads(project: Project) -> None:
    """RET-001 reads one table of seven."""
    folder = project.root / "migrations" / "RET-001-monthly-net-revenue" / "legacy"
    shutil.copytree(ROOT / "tests" / "golden" / "bundles" / "RET-001", folder)
    done = project.json("discover", "salesdb", "--from-lineage", "RET-001", "--domain", "shop")
    assert ids(done.ok()["written"]) == ["sys.shop.sales_order"]


# --- contracts that exist -------------------------------------------------------------------------


def test_an_existing_contract_is_compared_and_never_changed(project: Project) -> None:
    before = contracts(project)
    run = ("discover", "salesdb", "--domain", "sales", "--tables", "SalesOrder")
    data = project.json(*run).ok()
    assert data["written"] == []
    assert ids(data["existing"]) == ["sys.sales.sales_order"]
    assert data["existing"][0]["differences"] == [], "the contract of the repository is outdated"

    project.mutate("--drift")
    (entry,) = project.json(*run).ok()["existing"]
    text = " | ".join(entry["differences"])
    assert "SalesChannel" in text
    assert "CustomerID" in text
    assert len(entry["differences"]) == 2
    assert contracts(project) == before


def test_a_lost_column_is_a_difference(project: Project) -> None:
    project.sql("alter table dbo.SalesOrder drop column Status")
    run = ("discover", "salesdb", "--domain", "sales", "--tables", "SalesOrder")
    (entry,) = project.json(*run).ok()["existing"]
    assert len(entry["differences"]) == 1
    assert "Status" in entry["differences"][0]


def test_a_second_run_writes_nothing(project: Project) -> None:
    run = ("discover", "salesdb", "--domain", "shop", "--tables", "Store")
    assert ids(project.json(*run).ok()["written"]) == ["sys.shop.store"]
    before = contracts(project)
    again = project.json(*run).ok()
    assert (again["written"], ids(again["existing"])) == ([], ["sys.shop.store"])
    assert contracts(project) == before


# --- files and APIs -------------------------------------------------------------------------------


def test_discover_infers_a_contract_from_files(project: Project) -> None:
    data = project.json(
        "discover", "adspend_drop", "--pattern", "adspend_*.csv", "--name", "ad_spend_file"
    ).ok()
    assert ids(data["written"]) == ["sys.adspend_drop.ad_spend_file"]
    found = columns(project, "sys.adspend_drop.ad_spend_file")
    assert {name: column["logicalType"] for name, column in found.items()} == {
        "spend_date": "date",
        "campaign_code": "string",
        "spend_usd": "number",
        "impressions": "integer",
        "clicks": "integer",
    }
    assert_lint_passes(project)


def test_a_sample_needs_more_than_the_first_row(project: Project) -> None:
    """The first amount has no cents and the second one has; a code can look like a number."""
    for path in (project.root / DROPS).glob("*"):
        path.unlink()
    (project.root / DROPS / "adspend_2026-07-01.csv").write_text(
        "spend_date,campaign_code,spend_usd\n2026-07-01,001,5\n2026-07-01,002,5.25\n"
        "2026-07-01,X03,\n"
    )
    project.json(
        "discover", "adspend_drop", "--pattern", "adspend_*.csv", "--name", "ad_spend_file"
    ).ok()
    found = columns(project, "sys.adspend_drop.ad_spend_file")
    assert (found["campaign_code"]["logicalType"], found["spend_usd"]["logicalType"]) == (
        "string",
        "number",
    )
    assert not found["spend_usd"].get("required")


API = ("discover", "web_analytics_api", "--endpoint", "/touchpoints", "--record-path", "data")


def test_discover_infers_a_contract_from_an_api(project: Project) -> None:
    data = project.json(*API, "--name", "touchpoint").ok()
    assert ids(data["written"]) == ["sys.web_analytics_api.touchpoint"]
    found = columns(project, "sys.web_analytics_api.touchpoint")
    assert {name: column["logicalType"] for name, column in found.items()} == {
        "touchpoint_id": "integer",
        "visitor_id": "integer",
        "campaign_id": "integer",
        "channel_code": "string",
        "touched_at": "timestamp",
    }
    # Direct visits have no campaign.
    assert not found["campaign_id"].get("required")
    assert_lint_passes(project)


# --- mistakes -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        ["nosuch"],
        ["salesdb", "--tables", "SalesOrder,NoSuchTable"],
        ["salesdb", "--from-lineage", "RET-999"],
        ["adspend_drop"],
        ["adspend_drop", "--pattern", "adspend_*.csv"],
        ["web_analytics_api", "--name", "touchpoint"],
        ["salesdb", "--domain", "Not A Name"],
    ],
)
def test_wrong_usage_writes_nothing(pristine: Project, arguments: list[str]) -> None:
    before = contracts(pristine)
    done = pristine.json("discover", *arguments)
    assert done.code == 2, done.text
    assert "Traceback" not in done.text
    assert contracts(pristine) == before


def test_a_source_that_is_not_there_is_an_infrastructure_error(project: Project) -> None:
    before = contracts(project)
    (project.root / ".local/legacy/salesdb.duckdb").unlink()
    project.api_at("http://127.0.0.1:1")
    for run in (("discover", "salesdb"), (*API, "--name", "touchpoint")):
        done = project.json(*run)
        assert done.code == 3, done.text
    assert contracts(project) == before


def test_a_pattern_without_files_is_no_empty_contract(project: Project) -> None:
    before = contracts(project)
    done = project.json("discover", "adspend_drop", "--pattern", "none_*.csv", "--name", "nothing")
    assert done.code in (1, 2, 3), done.text
    assert "none_*.csv" in done.text
    assert contracts(project) == before
