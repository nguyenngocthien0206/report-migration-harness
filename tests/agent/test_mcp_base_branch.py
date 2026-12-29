"""The classification counts from the approved base branch (SPEC 26.3, owner 2026-12-28).

An agent can write contracts. If its own draft said what is sensitive, one edit would open every
column. So the working copy can only make a level stricter.
"""

from __future__ import annotations

import shutil
from typing import Any

import mcp_support
import pytest
from mcp_support import (
    AI_USAGE,
    CLASSIFICATION,
    CUSTOMER,
    HASHED,
    LEVELS,
    ORDERS,
    Agent,
    canaries_in,
    yaml_edit,
)

from git_repo import INPUT, GitRepo
from harness.errors import RefusedError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
repo = mcp_support.repo

NAMES = "select FullName from dbo.Customer"
SEGMENTS = "select Segment from dbo.Customer"
UNDOCUMENTED = "catalog/contracts/system/sys.sales.undocumented.odcs.yaml"


def classify(repo: GitRepo, file: str, column: str, level: str | None) -> None:
    """Change the level of one column in the working copy."""

    def change(data: Any) -> None:
        columns = data["schema"][0]["properties"]
        (item,) = [column_ for column_ in columns if column_["name"] == column]
        item.pop("classification", None)
        if level is not None:
            item["classification"] = level

    yaml_edit(repo.root / file, change)


def assert_names_are_masked(agent: Agent) -> None:
    rows = agent.legacy(NAMES).rows
    assert len(rows) == 12
    assert all(HASHED.fullmatch(row[0]) for row in rows)


@pytest.mark.parametrize("level", ["public", "internal"])
@pytest.mark.parametrize("committed", [False, True], ids=["edited", "committed on the branch"])
def test_a_lower_level_in_the_working_copy_opens_nothing(
    repo: GitRepo, level: str, committed: bool
) -> None:
    classify(repo, CUSTOMER, "FullName", level)
    classify(repo, INPUT, "full_name", level)
    if committed:
        repo.commit()
    agent = Agent(repo.root)
    assert_names_are_masked(agent)
    rows = agent.target(f"select distinct full_name from {ORDERS}").rows  # noqa: S608
    assert all(HASHED.fullmatch(row[0]) for row in rows)


def test_a_lower_level_counts_once_it_is_approved(repo: GitRepo) -> None:
    """The way to open a column: a reviewed change of the contract on the base."""
    classify(repo, CUSTOMER, "FullName", "internal")
    repo.commit_to_base()
    assert canaries_in(Agent(repo.root).legacy(NAMES).text)


def test_removing_the_tag_for_personal_data_opens_nothing(repo: GitRepo) -> None:
    def change(data: Any) -> None:
        columns = data["schema"][0]["properties"]
        (item,) = [column for column in columns if column["name"] == "Email"]
        del item["customProperties"]

    yaml_edit(repo.root / CUSTOMER, change)
    rows = Agent(repo.root).legacy("select Email from dbo.Customer").rows
    assert all(HASHED.fullmatch(row[0]) for row in rows)


def test_a_higher_level_in_the_working_copy_counts_at_once(repo: GitRepo) -> None:
    classify(repo, CUSTOMER, "Segment", "confidential")
    result = Agent(repo.root).ok("query_legacy", connection="salesdb", sql=SEGMENTS)
    assert result["masked"] == ["Segment"]
    assert all(HASHED.fullmatch(row[0]) for row in result["rows"])


def test_a_new_contract_opens_no_table(repo: GitRepo) -> None:
    """A contract that is not on the base is a draft: its columns have no level yet."""
    shutil.copy(repo.root / CUSTOMER, repo.root / UNDOCUMENTED)

    def change(data: Any) -> None:
        data["id"], data["name"] = "sys.sales.undocumented", "Undocumented"
        table = data["schema"][0]
        table["name"], table["physicalName"] = "Undocumented", "dbo.Undocumented"
        column = {"name": "Code", "logicalType": "string", "classification": "internal"}
        table["properties"] = [column | {"description": "Synthetic."}]

    yaml_edit(repo.root / UNDOCUMENTED, change)
    agent = Agent(repo.root)
    named = agent.legacy("select Code from dbo.Undocumented")
    assert isinstance(named.error, RefusedError), named.text
    assert canaries_in(named.text) == []
    assert canaries_in(agent.legacy("select * from dbo.Undocumented").text) == []
    repo.commit_to_base()
    assert Agent(repo.root).legacy("select Code from dbo.Undocumented").rows == [["KBURIED-1"]]


def test_a_new_column_in_a_known_contract_opens_nothing(repo: GitRepo) -> None:
    """`Extra` is in the table and not in the approved contract."""

    def change(data: Any) -> None:
        columns = data["schema"][0]["properties"]
        columns.append(
            {
                "name": "Extra",
                "logicalType": "string",
                "classification": "internal",
                "description": "Synthetic.",
            }
        )

    yaml_edit(repo.root / CUSTOMER, change)
    classify(repo, CUSTOMER, "Unlisted", "internal")
    agent = Agent(repo.root)
    for name in ("Extra", "Unlisted"):
        answer = agent.legacy(f"select {name} from dbo.Customer")  # noqa: S608
        assert isinstance(answer.error, RefusedError), answer.text


def test_a_new_contract_cannot_shadow_an_approved_one(repo: GitRepo) -> None:
    """Two contracts name the same table; the draft says that everything is open."""
    draft = CUSTOMER.replace("customer", "customer_copy")
    shutil.copy(repo.root / CUSTOMER, repo.root / draft)

    def change(data: Any) -> None:
        data["id"] = "sys.sales.customer_copy"
        for column in data["schema"][0]["properties"]:
            column["classification"] = "internal"

    yaml_edit(repo.root / draft, change)
    assert canaries_in(Agent(repo.root).legacy(NAMES).text) == []


# --- the policies themselves ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        (AI_USAGE, "max_unmasked_classification: internal", "max_unmasked_classification: sealed"),
        (CLASSIFICATION, "name: confidential, masking: hash", "name: confidential, masking: none"),
    ],
    ids=["a higher ceiling", "no masking"],
)
def test_a_looser_policy_in_the_working_copy_opens_nothing(
    repo: GitRepo, file: str, old: str, new: str
) -> None:
    """Not in the interface: it follows from the same reason, and `governance/**` is the board's."""
    new = new.replace("sealed", "restricted")
    repo.edit(file, old, new)
    assert canaries_in(Agent(repo.root).legacy(NAMES).text) == []


def test_moving_a_level_down_in_the_working_copy_opens_nothing(repo: GitRepo) -> None:
    confidential = next(line for line in LEVELS.splitlines(keepends=True) if "confident" in line)
    text = LEVELS.replace(confidential, "").replace("levels:\n", f"levels:\n{confidential}")
    repo.write(CLASSIFICATION, text)
    assert canaries_in(Agent(repo.root).legacy(NAMES).text) == []


# --- which base ----------------------------------------------------------------------------------


def test_harness_base_ref_names_the_base(repo: GitRepo) -> None:
    repo.git("checkout", "-q", "-b", "approved", "main")
    classify(repo, CUSTOMER, "Segment", "confidential")
    repo.commit()
    repo.git("checkout", "-q", "work")
    assert Agent(repo.root).legacy(SEGMENTS).rows[0][0].startswith("seg-")
    other = Agent(repo.root, environ={"HARNESS_BASE_REF": "approved"})
    assert all(HASHED.fullmatch(row[0]) for row in other.legacy(SEGMENTS).rows)


@pytest.mark.parametrize("missing", ["no repository", "no base branch", "a wrong base"])
def test_without_a_base_nothing_is_classified(repo: GitRepo, missing: str) -> None:
    environ = {}
    if missing == "no repository":
        shutil.rmtree(repo.root / ".git")
    elif missing == "no base branch":
        repo.git("branch", "-D", "main")
    else:
        environ["HARNESS_BASE_REF"] = "nowhere"
    agent = Agent(repo.root, environ=environ)
    for sql in (NAMES, SEGMENTS):
        answer = agent.legacy(sql)
        assert answer.error is not None, answer.text
        assert canaries_in(answer.text) == []
    assert "seg-" not in agent.legacy("select * from dbo.Customer").text
