"""A transform of the agent opens nothing: a value stays masked under any name (SPEC 26.3).

The contract of the mart says that `region` is internal, and the approved SQL makes that true. An
agent may write other SQL. Then the column shows what its new SQL reads.
"""

# ruff: noqa: S608 - the names in the queries are fixed
from __future__ import annotations

import json
from typing import Any

import duckdb
import mcp_support
import pytest
from mcp_support import CUSTOMER, HASHED, MART, ORDERS, TARGET_DB, Agent, canaries_in, yaml_edit

from git_repo import MART_SQL, GitRepo
from harness.core.config import load_config
from harness.core.parity.masked import masked_columns
from harness.core.project import Project
from harness.core.transform.builds import BUILDS, digest_of
from harness.core.transform.job import compile_relation
from harness.core.transform.schemas import default_binding
from harness.errors import RefusedError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
repo = mcp_support.repo

STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
REGION = f"select region from {MART}"
HEAD = "select '2026-02' as report_month, "
TAIL = " as region, 1 as net_revenue, 1 as order_count from orders"


def mart(value: str) -> str:
    """A mart with this value in the column `region`."""
    return f"{HEAD}{value}{TAIL}\n"


def build(repo: GitRepo, sql: str, *, value: str = "full_name") -> None:
    """Write the SQL of the mart and fill its table as that SQL would."""
    repo.write(MART_SQL, sql)
    with duckdb.connect(str(repo.root / TARGET_DB)) as connection:
        connection.execute(
            "create or replace table dev_marts.mart_monthly_net_revenue as "
            f"select '2026-02' as report_month, {value} as region, 1 as net_revenue, "
            "1 as order_count from dev_staging.stg_salesdb__sales_order"
        )
    note(repo)


def note(repo: GitRepo) -> None:
    """What a build writes down, also for SQL that the short function catalog here refuses."""
    project = Project.load(repo.root)
    config = load_config(repo.root, {})
    binding = default_binding(config, "duckdb")
    for name, spec in sorted(project.by_id("transform").items()):
        place = compile_relation(project, config, name, "dev", binding, "duckdb")
        text = json.dumps({"built_from": [digest_of(project, spec)]})
        repo.write(f"{BUILDS}/{'.'.join(place)}.json", text)


@pytest.mark.parametrize(
    "sql",
    [
        mart("full_name"),
        mart("max(full_name)"),
        mart("substring(full_name, 1, 40)"),
        mart("concat(region_code, '-', full_name)"),
        mart("(select max(full_name) from orders)"),
        mart("case when full_name = 'x' then region_code else full_name end"),
        f"with a as (select full_name as r from orders) {HEAD}r{TAIL.replace('orders', 'a')}",
        f"{mart('region_code')} union all {mart('full_name')}",
    ],
)
def test_a_sensitive_value_under_another_name_is_masked(repo: GitRepo, sql: str) -> None:
    build(repo, sql)
    answer = Agent(repo.root).target(REGION)
    assert canaries_in(answer.text) == []
    assert answer.rows
    assert all(row[0] is None or HASHED.fullmatch(row[0]) for row in answer.rows)


def test_a_profile_hides_it_too(repo: GitRepo) -> None:
    build(repo, mart("full_name"))
    result = Agent(repo.root).ok("profile_table", table=MART.strip('"'))
    assert "region" in result["masked"]
    assert canaries_in(result) == []


def test_sql_that_nobody_can_follow_shows_nothing(repo: GitRepo) -> None:
    build(repo, mart("region_code"))
    repo.write(MART_SQL, "select * from orders where (")
    note(repo)
    answer = Agent(repo.root).target(REGION)
    assert isinstance(answer.error, RefusedError), answer.text
    assert canaries_in(answer.text) == []


def test_a_value_that_staging_renames_stays_masked_in_the_mart(repo: GitRepo) -> None:
    """The mart itself did not change."""
    repo.edit(STAGING_SQL, "trim(region_code) as", "cast(customer_id as string) as")
    note(repo)
    agent = Agent(repo.root)
    for sql in (REGION, f"select region_code from {ORDERS}"):
        result = agent.ok("query_target", sql=sql)
        assert result["masked"], result
        assert all(HASHED.fullmatch(row[0]) for row in result["rows"])


@pytest.mark.parametrize("value", ["region_code", "'HN'", "cast(count(full_name) as string)"])
def test_other_sql_without_sensitive_values_is_shown(repo: GitRepo, value: str) -> None:
    """An agent has to see its numbers, or it cannot find a mistake."""
    build(repo, mart(value), value="region_code")
    assert Agent(repo.root).target(REGION).rows[0] == ["HN"]


def test_going_back_to_the_approved_sql_does_not_open_the_old_table(repo: GitRepo) -> None:
    approved = (repo.root / MART_SQL).read_text(encoding="utf-8")
    build(repo, mart("full_name"))
    repo.write(MART_SQL, approved)
    answer = Agent(repo.root).target(REGION)
    assert isinstance(answer.error, RefusedError), answer.text
    assert "harness transform build" in answer.text
    assert canaries_in(answer.text) == []


def test_new_sql_does_not_open_a_table_that_was_never_built_from_it(repo: GitRepo) -> None:
    repo.write(MART_SQL, mart("region_code"))
    assert isinstance(Agent(repo.root).target(REGION).error, RefusedError)


def test_the_sql_counts_as_soon_as_it_is_approved(repo: GitRepo) -> None:
    """A human looked at the SQL and at the level together."""
    build(repo, mart("substring(full_name, 1, 1)"), value="'Q'")
    assert HASHED.fullmatch(Agent(repo.root).target(REGION).rows[0][0])
    repo.commit_to_base()
    assert Agent(repo.root).target(REGION).rows[0] == ["Q"]


# --- which base ----------------------------------------------------------------------------------


def test_a_commit_to_the_base_opens_nothing_in_a_running_session(repo: GitRepo) -> None:
    build(repo, mart("full_name"))
    agent = Agent(repo.root)
    agent.ok("list_migrations")
    repo.commit_to_base()
    answer = agent.target(REGION)
    assert canaries_in(answer.text) == []
    assert all(HASHED.fullmatch(row[0]) for row in answer.rows if row[0])


def test_the_branch_of_the_remote_counts_before_the_local_one(repo: GitRepo) -> None:
    """Whoever pushes there went through a review. A local branch moves with one command."""
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    build(repo, mart("full_name"))
    repo.commit_to_base()
    answer = Agent(repo.root).target(REGION)
    assert canaries_in(answer.text) == []
    assert answer.rows


# --- two tables in one contract ------------------------------------------------------------------


def test_a_column_does_not_take_the_level_of_another_table(repo: GitRepo) -> None:
    """`Extra` has no level. A second table in the contract has a column of that name with one."""

    def change(data: Any) -> None:
        other: dict[str, Any] = {"name": "Other", "physicalName": "dbo.Other", "properties": []}
        column = {"name": "Extra", "logicalType": "string", "classification": "internal"}
        other["properties"] = [column | {"description": "Synthetic."}]
        data["schema"].append(other)

    yaml_edit(repo.root / CUSTOMER, change)
    repo.commit_to_base()
    answer = Agent(repo.root).legacy("select Extra from dbo.Customer")
    assert isinstance(answer.error, RefusedError), answer.text


# --- what verify writes --------------------------------------------------------------------------


def test_the_evidence_hides_the_same_columns(repo: GitRepo) -> None:
    def hidden() -> set[str]:
        project = Project.load(repo.root)
        return masked_columns(project, project.by_id("contract")[MART.strip('"')].data)

    assert hidden() == set()
    repo.write(MART_SQL, mart("full_name"))
    assert hidden() == {"region"}
    repo.write(MART_SQL, mart("region_code"))
    assert hidden() == set()
