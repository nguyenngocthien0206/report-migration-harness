"""SPEC 24 criterion 17, `ai_usage` bullet, the audit log (26.5) and SEC-003.

The policy decides which tools an agent has, and where. Every call leaves one line, refused or not,
without a value of the result and without a secret.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import mcp_support
import pytest
from mcp_support import (
    AI_USAGE,
    DATA_TOOLS,
    LEGACY_DB,
    MART,
    ORDERS,
    TOOLS,
    Agent,
    canaries_in,
    tool_calls,
    yaml_edit,
)

from git_repo import GitRepo
from harness.errors import RefusedError

clean_machine = mcp_support.clean_machine
pristine_project = mcp_support.pristine_project
repo = mcp_support.repo

DATA_CALLS: dict[str, dict[str, Any]] = {
    "discover_schema": {"connection": "salesdb"},
    "query_legacy": {"connection": "salesdb", "sql": "select Segment from dbo.Customer"},
    "query_target": {"sql": f"select region from {MART}"},  # noqa: S608
    "profile_table": {"table": "dbo.Customer", "connection": "salesdb"},
}


def policy(repo: GitRepo, **values: Any) -> None:
    """Change `ai_usage.yaml` on the approved base."""
    yaml_edit(repo.root / AI_USAGE, lambda data: data.update(values))
    repo.commit_to_base()


# --- ai_usage ------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool", DATA_TOOLS)
def test_without_the_policy_no_agent_sees_data(repo: GitRepo, tool: str) -> None:
    (repo.root / AI_USAGE).unlink()
    repo.commit_to_base()
    agent = Agent(repo.root)
    answer = agent.call(tool, **DATA_CALLS[tool])
    assert isinstance(answer.error, RefusedError)
    assert "ai_usage" in answer.text
    agent.ok("list_migrations")  # the other tools still work


@pytest.mark.parametrize("env", ["uat", "prod"])
def test_an_environment_that_the_policy_does_not_allow_gives_nothing(
    repo: GitRepo, env: str
) -> None:
    """Every tool, not only the data tools: `rule: no data from uat or prod reaches agents`."""
    agent = Agent(repo.root, env=env)
    assert agent.names == set()
    for tool in ("list_migrations", "query_target"):
        answer = agent.call(tool, **DATA_CALLS.get(tool, {}))
        assert isinstance(answer.error, RefusedError)
        assert env in answer.text


def test_an_allowed_pattern_does_not_open_an_environment_that_is_not_allowed(
    repo: GitRepo,
) -> None:
    policy(repo, mcp_tools_allowed_by_env={"dev": ["*"], "uat": ["*"], "prod": []})
    agent = Agent(repo.root, env="uat")
    assert isinstance(agent.call("list_migrations").error, RefusedError)


def test_only_tools_that_match_a_pattern_are_listed_and_run(repo: GitRepo) -> None:
    policy(repo, mcp_tools_allowed_by_env={"dev": ["get_*", "list_migrations"]})
    agent = Agent(repo.root)
    wanted = {name for name in TOOLS if name.startswith("get_")} | {"list_migrations"}
    assert agent.names == wanted
    agent.ok("list_migrations")
    for tool in ("query_legacy", "verify"):
        arguments = DATA_CALLS.get(tool, {"migration": "RET-001"})
        assert isinstance(agent.call(tool, **arguments).error, RefusedError)


@pytest.mark.parametrize("allowed", [{"dev": []}, {"uat": ["*"]}], ids=["none", "not named"])
def test_an_environment_without_patterns_has_no_tools(
    repo: GitRepo, allowed: dict[str, list[str]]
) -> None:
    policy(repo, mcp_tools_allowed_by_env=allowed)
    agent = Agent(repo.root)
    assert agent.names == set()
    assert isinstance(agent.call("list_migrations").error, RefusedError)


def test_the_ceiling_of_the_policy_counts(repo: GitRepo) -> None:
    """SPEC 24 criterion 17: data above the ceiling is refused. Lower it, and more is masked;
    `public` leaves `internal`, which has no masking, above the ceiling."""
    sql = "select Segment from dbo.Customer"
    assert Agent(repo.root).legacy(sql).rows[0][0].startswith("seg-")
    policy(repo, max_unmasked_classification="public")
    answer = Agent(repo.root).legacy(sql)
    assert isinstance(answer.error, RefusedError)
    assert "Segment" in answer.text


def test_an_unknown_ceiling_opens_nothing(repo: GitRepo) -> None:
    policy(repo, max_unmasked_classification="whatever")
    answer = Agent(repo.root).legacy("select FullName, Segment from dbo.Customer")
    assert answer.error is not None
    assert canaries_in(answer.text) == []


# --- the audit log -------------------------------------------------------------------------------


def test_every_call_leaves_one_line(repo: GitRepo) -> None:
    agent = Agent(repo.root)
    agent.ok("list_migrations")
    agent.ok("query_target", sql=f"select full_name from {ORDERS}", max_rows=2)  # noqa: S608
    agent.legacy("drop table dbo.Customer")
    agent.call("get_contract", contract="mart.nothing")
    lines = tool_calls(repo.root)
    assert [line["tool"] for line in lines] == [
        *("list_migrations", "query_target", "query_legacy", "get_contract")
    ]
    assert [line["outcome"] for line in lines][:3] == ["ok", "ok", "refused"]
    assert lines[3]["outcome"] in {"refused", "error"}
    assert {(line["by"], line["env"]) for line in lines} == {("agent:mcp", "dev")}
    assert all(line["at"].endswith("Z") for line in lines)
    data = lines[1]
    assert (data["rows"], data["masked"]) == (2, ["full_name"])
    assert data["arguments"]["max_rows"] == 2
    assert lines[2]["arguments"]["sql"] == "drop table dbo.Customer"


def test_the_log_holds_no_value_of_a_result(repo: GitRepo) -> None:
    """Not even a masked or an open one: who may read the log is another question."""
    agent = Agent(repo.root)
    rows = agent.legacy("select FullName, Segment from dbo.Customer").rows
    agent.call("profile_table", table="dbo.Customer", connection="salesdb")
    text = json.dumps(tool_calls(repo.root))
    assert canaries_in(text) == []
    assert [value for row in rows for value in row if value in text] == []


def test_a_call_refused_by_the_policy_is_logged(repo: GitRepo) -> None:
    Agent(repo.root, env="prod").call("list_migrations")
    policy(repo, mcp_tools_allowed_by_env={"dev": ["get_*"]})
    Agent(repo.root).call("verify", migration="RET-001")
    found = [(line["tool"], line["env"], line["outcome"]) for line in tool_calls(repo.root)]
    assert found == [("list_migrations", "prod", "refused"), ("verify", "dev", "refused")]


def test_the_log_only_grows(repo: GitRepo) -> None:
    path = repo.root / mcp_support.AUDIT
    path.parent.mkdir(parents=True)
    path.write_text('{"event": "state_changed", "by": "somebody"}\n', encoding="utf-8")
    before = path.read_bytes()
    Agent(repo.root).ok("list_migrations")
    assert path.read_bytes().startswith(before)
    assert len(path.read_bytes().splitlines()) == 2


# --- SEC-003: no secret in a result, an error or the log -----------------------------------------

WORD = "kanari7c1f4e"
SECRETS = {
    "WEB_ANALYTICS_TOKEN": f"token-{WORD}",
    "SMTP_URL": f"smtp://mailer:{WORD}@127.0.0.1:2525",  # pragma: allowlist secret
    "SLACK_WEBHOOK_URL": f"http://127.0.0.1:9/hooks/{WORD}",
}


def written(root: Path) -> str:
    """Everything below `.harness/`: the audit log and the requests."""
    files = sorted(path for path in (root / ".harness").rglob("*") if path.is_file())
    assert files
    return "\n".join(path.read_text(encoding="utf-8") for path in files)


def test_the_address_of_a_database_shows_nowhere(repo: GitRepo) -> None:
    folder = repo.root.parent / WORD
    folder.mkdir()
    shutil.move(repo.root / LEGACY_DB, folder / "salesdb.duckdb")
    agent = Agent(
        repo.root, environ={"SALESDB_URL": f"duckdb:///{folder / 'salesdb.duckdb'}", **SECRETS}
    )
    texts = [agent.call(tool, **DATA_CALLS[tool]).text for tool in DATA_TOOLS]
    assert "seg-01" in texts[1], "the query ran on that address"
    texts.append(agent.legacy("select nothing from dbo.Customer").text)
    texts.append(agent.legacy("select cast(Segment as int) from dbo.Customer").text)
    assert [text for text in texts if WORD in text] == []
    assert WORD not in written(repo.root)


@pytest.mark.parametrize(
    "address",
    [
        f"duckdb:////nowhere/{WORD}/salesdb.duckdb",
        f"mssql+pyodbc://reader:{WORD}@127.0.0.1:1/SalesDB",  # pragma: allowlist secret
        f"no address at all {WORD}",
    ],
    ids=["no such file", "server that does not answer", "not an address"],
)
@pytest.mark.parametrize("tool", ["discover_schema", "query_legacy", "profile_table"])
def test_a_connection_error_hides_the_address(repo: GitRepo, address: str, tool: str) -> None:
    """Drivers like to quote the address that failed."""
    agent = Agent(repo.root, environ={"SALESDB_URL": address})
    answer = agent.call(tool, **DATA_CALLS[tool])
    assert answer.error is not None
    assert WORD not in answer.text
    assert WORD not in repr(answer.error)
    assert WORD not in written(repo.root)


def test_a_secret_that_the_agent_names_itself_is_hidden(repo: GitRepo) -> None:
    """It may have found the value elsewhere; the harness does not keep or repeat it."""
    agent = Agent(repo.root, environ=SECRETS)
    token = SECRETS["WEB_ANALYTICS_TOKEN"]
    shown = [
        agent.legacy(f"select '{token}' as v, Segment from dbo.Customer").text,  # noqa: S608
        agent.legacy(f"select {token} from dbo.Customer").text,  # noqa: S608
        agent.call("get_contract", contract=token).text,
        agent.call(token).text,
        agent.call(
            "request_state_change", migration="RET-001", to="verified", reason=f"see {token}"
        ).text,
    ]
    assert [text for text in shown if WORD in text] == []
    log = written(repo.root)
    assert WORD not in log
    assert "***" in log
    assert len(tool_calls(repo.root)) == len(shown)
