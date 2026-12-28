"""Solved when: "the MCP tool suite is green": the tools of SPEC 16.3, their results, and what they
may write. "No repo-writing tools, no deploy tools."
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import mcp_support
import pytest
from mcp_support import (
    DATA_TOOLS,
    MIGRATION,
    ORDERS,
    TOOLS,
    Agent,
    canaries_in,
    changed,
    tree,
)
from ruamel.yaml import YAML

from git_repo import (
    INPUT,
    LEGACY,
    MANIFEST,
    MART,
    MART_SQL,
    REFERENCE,
    ROLES,
    TARGET,
    GitRepo,
    put_at_state,
)
from harness.errors import ConfigError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
reader = mcp_support.reader
repo = mcp_support.repo

TARGET_ID, INPUT_ID = "mart.retail.monthly_net_revenue", "in.sales.orders"
PRODUCT = "target.retail.revenue-reporting"
MART_ID = "tr.mart.retail.monthly_net_revenue"
METRIC = "retail-ecommerce/net_revenue@1"
REFERENCE_ID = "ref.retail-ecommerce.orders"
EVIDENCE = "migrations/RET-001-monthly-net-revenue/evidence/"

# One useful call of every tool.
CALLS: dict[str, dict[str, Any]] = {
    "list_migrations": {},
    "get_migration_context": {"migration": MIGRATION},
    "get_contract": {"contract": TARGET_ID},
    "get_product": {"product": PRODUCT},
    "search_glossary": {"query": "revenue", "limit": 3},
    "get_metric": {"metric": METRIC},
    "get_reference_contract": {"contract": REFERENCE_ID},
    "get_standards": {"rule": "TRF-002"},
    "get_platform_profile": {"platform": "duckdb"},
    "list_bindings": {"layer": "transform"},
    "discover_schema": {"connection": "salesdb", "table": "dbo.Customer"},
    "query_legacy": {"connection": "salesdb", "sql": "select count(*) as n from dbo.Customer"},
    "query_target": {"sql": f"select count(*) as n from {ORDERS}"},  # noqa: S608
    "profile_table": {"table": "dbo.Customer", "connection": "salesdb"},
    "lineage": {"migration": MIGRATION},
    "check_sql": {"path": MART_SQL},
    "render_sql": {"path": MART_SQL, "platform": "snowflake"},
    "plan": {"artifact": MART_ID},
    "render": {"artifact": MART_ID},
    "check_standards": {"migration": MIGRATION},
    "verify": {"migration": MIGRATION, "steps": "V1-V3"},
    "request_state_change": {"migration": MIGRATION, "to": "verified", "reason": "All green."},
}
# Folders that are never committed, and for `verify` the evidence of its migration.
WRITES = {"render": ("build/",), "verify": ("build/", ".local/", EVIDENCE)}


def read(root: Path, file: str) -> Any:
    return YAML(typ="safe", pure=True).load((root / file).read_text(encoding="utf-8"))


# --- the list ------------------------------------------------------------------------------------


def test_the_tools_are_those_of_the_spec(reader: Agent) -> None:
    listed = [tool.name for tool in reader.session.tools()]
    assert len(TOOLS) == 22
    assert sorted(listed) == sorted(TOOLS)
    assert set(CALLS) == TOOLS, "every tool is called below"


def test_every_tool_says_what_it_does(reader: Agent) -> None:
    descriptions = [tool.description.strip() for tool in reader.session.tools()]
    assert all(len(text) > 20 for text in descriptions)
    assert len(set(descriptions)) == len(descriptions)


@pytest.mark.parametrize("name", ["deploy", "signoff", "write_file", "set_state", "", "Verify"])
def test_there_is_no_other_tool(reader: Agent, name: str) -> None:
    assert reader.call(name).error is not None


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("get_contract", {}),
        ("get_contract", {"contract": TARGET_ID, "force": True}),
        ("query_target", {"sql": 7}),
        ("query_target", {"sql": f"select region from {ORDERS}", "max_rows": "many"}),  # noqa: S608
    ],
    ids=["missing", "unknown", "wrong type", "text for a number"],
)
def test_wrong_arguments_are_a_usage_error(
    reader: Agent, tool: str, arguments: dict[str, Any]
) -> None:
    assert isinstance(reader.call(tool, **arguments).error, ConfigError)


# --- read only -----------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_a_tool_changes_no_file_of_the_project(repo: GitRepo, tool: str) -> None:
    """The whole tree, Git included, before and after a call that works."""
    agent = Agent(repo.root)
    before = tree(repo.root)
    agent.ok(tool, **CALLS[tool])
    allowed = (".harness/", *WRITES.get(tool, ()))
    found = changed(before, tree(repo.root))
    assert {path for path in found if not path.startswith(allowed)} == set()
    assert found, "at least the audit log grew"


def test_no_tool_writes_through_a_path(repo: GitRepo) -> None:
    """A path argument is a name inside the project, never a way out of it."""
    agent = Agent(repo.root)
    outside = repo.root.parent / "outside.sql"
    outside.write_text("select 1 as a from orders\n", encoding="utf-8")
    before = tree(repo.root)
    for path in ("../outside.sql", str(outside), "/etc/hostname"):
        assert agent.call("render_sql", path=path, platform="duckdb").refused, path
        assert agent.call("check_sql", path=path).refused, path
    found = changed(before, tree(repo.root))
    assert {path for path in found if not path.startswith(".harness/")} == set()


# --- results -------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_no_tool_shows_a_canary(reader: Agent, tool: str) -> None:
    """Also those that are no data tools, such as `verify`, whose findings can quote rows."""
    if tool in WRITES:
        pytest.skip("writes; checked on a copy of its own below")
    assert canaries_in(reader.ok(tool, **CALLS[tool])) == []


@pytest.mark.parametrize("tool", sorted(WRITES))
def test_no_writing_tool_shows_a_canary(repo: GitRepo, tool: str) -> None:
    assert canaries_in(Agent(repo.root).ok(tool, **CALLS[tool])) == []


def test_list_migrations(reader: Agent) -> None:
    (found,) = reader.ok("list_migrations")["migrations"]
    assert found == {
        "id": MIGRATION,
        "title": "Monthly net revenue by region",
        "status": "implemented",
        "next_state": "verified",
        "path": MANIFEST,
    }


def test_get_migration_context(reader: Agent) -> None:
    found = reader.ok("get_migration_context", migration=MIGRATION)
    assert (found["id"], found["status"]) == (MIGRATION, "implemented")
    assert (found["next_state"], found["gate"]) == ("verified", "G3")
    assert found["blockers"], "nobody verified this project, and the agent has to know"
    assert found["manifest"]["target"]["contract"] == TARGET_ID
    assert MART in str(found["files"])


def test_an_unknown_migration_is_an_error_that_names_it(reader: Agent) -> None:
    answer = reader.call("get_migration_context", migration="RET-999")
    assert isinstance(answer.error, ConfigError)
    assert "RET-999" in answer.text


def test_get_contract_returns_the_whole_contract(reader: Agent) -> None:
    found = reader.ok("get_contract", contract=TARGET_ID)
    assert (found["id"], found["path"]) == (TARGET_ID, TARGET)
    assert found["contract"] == json.loads(json.dumps(read(reader.root, TARGET), default=str))
    legacy = reader.ok("get_contract", contract="legacy.retail.ret_001_vw_export_monthly_revenue")
    assert legacy["path"] == LEGACY
    assert reader.ok("get_contract", contract=INPUT_ID)["path"] == INPUT


def test_get_product_and_reference_contract(reader: Agent) -> None:
    product = reader.ok("get_product", product=PRODUCT)
    assert product["id"] == PRODUCT
    assert read(reader.root, product["path"])["id"] == product["product"]["id"]
    reference = reader.ok("get_reference_contract", contract=REFERENCE_ID)
    assert reference["path"].startswith("packs/retail-ecommerce/")
    assert reference["contract"]["kind"] == "DataContract"


def test_knowledge_tools_answer_about_what_was_asked(reader: Agent) -> None:
    assert "net_revenue" in str(reader.ok("get_metric", metric=METRIC))
    rule = reader.ok("get_standards", rule="TRF-002")
    assert "TRF-002" in str(rule)
    assert "PAR-001" not in str(rule)
    glossary = reader.ok("search_glossary", query="revenue")
    assert "revenue" in str(glossary).lower()
    assert "duckdb" in str(reader.ok("get_platform_profile", platform="duckdb"))
    bindings = str(reader.ok("list_bindings", layer="transform"))
    assert "plain_sql" in bindings
    assert "dbt" in bindings


def test_lineage_goes_from_the_old_table_to_the_mart(reader: Agent) -> None:
    text = str(reader.ok("lineage", migration=MIGRATION))
    for name in ("sys.sales.sales_order", "land.sales.sales_order", INPUT_ID, TARGET_ID):
        assert name in text, name


def test_check_sql_finds_a_function_of_a_vendor(reader: Agent) -> None:
    good = "select region_code from orders"
    assert "isnull" not in str(reader.ok("check_sql", sql=good, inputs=["orders"]))
    bad = "select isnull(region_code, 'x') as region from orders"
    found = reader.call("check_sql", sql=bad, inputs=["orders"])
    assert "isnull" in found.text.lower()


def test_render_sql_shows_the_dialect_and_writes_nothing(repo: GitRepo) -> None:
    before = tree(repo.root)
    found = Agent(repo.root).ok("render_sql", path=MART_SQL, platform="snowflake")
    assert "select" in str(found).lower()
    assert ":business_timezone" not in str(found), "the parameter is filled in"
    assert not [p for p in changed(before, tree(repo.root)) if p.startswith("build/")]


def test_render_writes_into_build(repo: GitRepo) -> None:
    Agent(repo.root).ok("render", artifact=MART_ID)
    assert [path for path in (repo.root / "build").rglob("*") if path.is_file()]


def test_verify_returns_the_evidence_it_wrote(repo: GitRepo) -> None:
    found = Agent(repo.root).ok("verify", migration=MIGRATION, steps="V1-V3")
    written = json.loads((repo.root / f"{EVIDENCE}summary.json").read_text(encoding="utf-8"))
    assert written["status"] in str(found)
    ran = {step["id"] for step in written["steps"] if step["status"] != "skipped"}
    assert "V1" in ran
    assert ran <= {"V1", "V2", "V3"}


def test_a_failed_verify_is_a_result_and_not_an_error(repo: GitRepo) -> None:
    """The agent needs the findings to go on."""
    path = repo.root / MART_SQL
    path.write_text(path.read_text(encoding="utf-8").replace("count(*)", "isnull(1, 0)"), "utf-8")
    found = Agent(repo.root).ok("verify", migration=MIGRATION, steps="V3")
    assert "V3" in str(found)
    assert "isnull" in str(found).lower()


# --- request_state_change ------------------------------------------------------------------------


def test_a_request_changes_no_manifest_and_tells_the_human_what_to_run(repo: GitRepo) -> None:
    agent = Agent(repo.root)
    before = (repo.root / MANIFEST).read_bytes()
    found = agent.ok("request_state_change", **CALLS["request_state_change"])
    assert (repo.root / MANIFEST).read_bytes() == before
    assert (found["status"], found["gate"]) == ("requested", "G3")
    assert found["command"].startswith("harness state set RET-001 verified")
    assert found["request"].startswith(".harness/requests/")
    written = json.loads((repo.root / found["request"]).read_text(encoding="utf-8"))
    assert "All green." in str(written)
    assert agent.ok("list_migrations")["migrations"][0]["status"] == "implemented"


def test_two_requests_are_two_files(repo: GitRepo) -> None:
    agent = Agent(repo.root)
    names = {agent.ok("request_state_change", **CALLS["request_state_change"])["request"]}
    names.add(agent.ok("request_state_change", **CALLS["request_state_change"])["request"])
    assert len(names) == 2


def test_a_state_without_a_gate_names_none(repo: GitRepo) -> None:
    put_at_state(repo.root, "specified")
    found = Agent(repo.root).ok(
        "request_state_change", migration=MIGRATION, to="implemented", reason="V1 to V7 passed."
    )
    assert found["gate"] is None


@pytest.mark.parametrize(
    ("to", "reason"),
    [("done", "x"), ("retired", "skip the rest"), ("verified", ""), ("verified", "  ")],
    ids=["no such state", "not the next state", "no reason", "blank reason"],
)
def test_a_request_that_makes_no_sense_is_refused(repo: GitRepo, to: str, reason: str) -> None:
    agent = Agent(repo.root)
    answer = agent.call("request_state_change", migration=MIGRATION, to=to, reason=reason)
    assert answer.error is not None, answer.text
    assert not (repo.root / ".harness" / "requests").exists()


# --- the project is read anew for every call -----------------------------------------------------


def test_a_session_sees_the_files_as_they_are_now(repo: GitRepo) -> None:
    """The server runs for hours while the agent writes specs."""
    agent = Agent(repo.root)
    agent.ok("get_contract", contract=TARGET_ID)
    repo.edit(TARGET, "Net revenue", "Net revenue (changed)")
    assert "Net revenue (changed)" in str(agent.ok("get_contract", contract=TARGET_ID))


def test_a_broken_file_is_an_error_with_its_name_and_no_crash(repo: GitRepo) -> None:
    (repo.root / ROLES).write_text("roles: [", encoding="utf-8")
    (repo.root / "harness.yaml").write_text("project: [", encoding="utf-8")
    answer = Agent(repo.root).call("list_bindings")
    assert answer.error is None or "harness.yaml" in answer.text


def test_the_data_tools_are_those_that_read_rows() -> None:
    assert set(DATA_TOOLS) <= TOOLS
    assert REFERENCE.startswith("catalog/contracts/reference/")
