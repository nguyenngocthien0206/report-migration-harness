"""`harness sql check|render` as a user runs it: exit codes 0/1/2 and the JSON shape (SPEC 7.2).

Solved when (canonical-sql): a canonical file using a vendor function fails NEU-002 with a hint
suggesting the canonical function; a mart that uses `:business_timezone` without
`harness.businessTimezone` in its output contract fails `harness sql check`; the rendered SQL
holds the declared zone as a literal.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlglot
from ruamel.yaml import YAML

type Run = Callable[..., subprocess.CompletedProcess[str]]
type Edit = Callable[[str, str, str], int]

TARGET = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
ZONE = "Asia/Ho_Chi_Minh"


@pytest.fixture(autouse=True)
def no_agent_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """The commands must not need the variables that `harness.yaml` mentions."""
    monkeypatch.delenv("AGENT_CMD", raising=False)


def remove_zone(root: Path) -> None:
    yaml = YAML()
    path = root / TARGET
    data = yaml.load(path.read_text(encoding="utf-8"))
    entries = data["customProperties"]
    kept = [e for e in entries if e["property"] != "harness.businessTimezone"]
    entries.clear()
    entries.extend(kept)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def check_report(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode in {0, 1}, result.stderr
    payload: dict[str, Any] = json.loads(result.stdout)
    assert set(payload) == {"status", "file", "findings"}
    assert payload["status"] == ("fail" if payload["findings"] else "pass")
    assert result.returncode == (1 if payload["findings"] else 0)
    for finding in payload["findings"]:
        assert set(finding) == {"rule", "severity", "message", "hint", "location"}
        assert finding["rule"] == "NEU-002"
        assert finding["severity"] == "error"
        assert finding["location"].partition(":")[0] == payload["file"]
    return payload


# --- harness sql check ------------------------------------------------------------------------


@pytest.mark.parametrize("file", [MART_SQL, STAGING_SQL])
def test_check_passes_on_the_example(run_tool: Run, examples: Path, file: str) -> None:
    payload = check_report(run_tool("harness", "sql", "check", str(examples / file), "--json"))
    assert payload == {"status": "pass", "file": file, "findings": []}


def test_check_finds_the_project_from_a_relative_path(run_tool: Run, repo_root: Path) -> None:
    result = run_tool(
        "harness", "sql", "check", f"tests/fixtures/examples/{MART_SQL}", "--json", cwd=repo_root
    )
    assert check_report(result)["status"] == "pass"


def test_check_with_root_from_another_folder(run_tool: Run, examples: Path, tmp_path: Path) -> None:
    result = run_tool(
        "harness", "sql", "check", str(examples / MART_SQL), "--root", str(examples), "--json",
        cwd=tmp_path,
    )  # fmt: skip
    assert check_report(result)["status"] == "pass"


def test_check_text_output_of_a_clean_file(run_tool: Run, examples: Path) -> None:
    result = run_tool("harness", "sql", "check", str(examples / MART_SQL))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


def test_check_fails_on_a_vendor_function_with_the_canonical_hint(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    line = edit(MART_SQL, "region_code as region,", "nvl(region_code, 'none') as region,")
    payload = check_report(run_tool("harness", "sql", "check", str(project / MART_SQL), "--json"))
    assert payload["status"] == "fail"
    found = [f for f in payload["findings"] if "nvl" in f["message"].lower()]
    assert [f["location"] for f in found] == [f"{MART_SQL}:{line}"]
    assert "coalesce" in found[0]["hint"]


def test_check_text_output_shows_location_rule_and_hint(
    run_tool: Run, project: Path, edit: Edit
) -> None:
    line = edit(MART_SQL, "region_code as region,", "nvl(region_code, 'none') as region,")
    result = run_tool("harness", "sql", "check", str(project / MART_SQL))
    assert result.returncode == 1, result.stderr
    assert f"{MART_SQL}:{line}" in result.stdout
    assert "NEU-002" in result.stdout
    assert "coalesce" in result.stdout


def test_check_fails_when_the_contract_declares_no_business_timezone(
    run_tool: Run, project: Path
) -> None:
    remove_zone(project)
    payload = check_report(run_tool("harness", "sql", "check", str(project / MART_SQL), "--json"))
    assert payload["status"] == "fail"
    assert any(
        "harness.businessTimezone" in f"{f['message']} {f['hint']}" for f in payload["findings"]
    )


def test_check_of_a_missing_file_is_a_usage_error(run_tool: Run, examples: Path) -> None:
    result = run_tool("harness", "sql", "check", str(examples / "transforms/missing.sql"))
    assert result.returncode == 2
    assert "missing.sql" in result.stderr


def test_check_of_a_file_no_transform_names_is_a_usage_error(run_tool: Run, project: Path) -> None:
    orphan = project / "transforms/mart/retail/orphan.sql"
    orphan.write_text("select order_id from orders\n", encoding="utf-8")
    result = run_tool("harness", "sql", "check", str(orphan), "--json")
    assert result.returncode == 2
    assert "error" in json.loads(result.stdout)


def test_check_of_a_file_outside_the_root_is_a_usage_error(
    run_tool: Run, examples: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.sql"
    outside.write_text("select 1 as one\n", encoding="utf-8")
    result = run_tool("harness", "sql", "check", str(outside), "--root", str(examples))
    assert result.returncode == 2


# --- harness sql render -----------------------------------------------------------------------


def test_render_prints_platform_sql_with_the_zone_literal(run_tool: Run, examples: Path) -> None:
    result = run_tool(
        "harness", "sql", "render", str(examples / MART_SQL), "--platform", "databricks"
    )
    assert result.returncode == 0, result.stderr
    assert f"'{ZONE}'" in result.stdout
    assert "business_timezone" not in result.stdout
    assert sqlglot.parse_one(result.stdout, read="databricks") is not None


DIALECTS = {
    "duckdb": "duckdb",
    "databricks": "databricks",
    "fabric": "fabric",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "clickhouse": "clickhouse",
}


@pytest.mark.parametrize("file", [MART_SQL, STAGING_SQL])
@pytest.mark.parametrize("platform", sorted(DIALECTS))
def test_render_works_on_every_platform(
    run_tool: Run, examples: Path, file: str, platform: str
) -> None:
    result = run_tool("harness", "sql", "render", str(examples / file), "--platform", platform)
    assert result.returncode == 0, result.stderr
    # IANA names reach Fabric only through its map to Windows names.
    assert "'Asia/Ho_Chi_Minh'" in result.stdout
    if platform == "fabric":
        assert "'SE Asia Standard Time'" in result.stdout
    assert sqlglot.parse_one(result.stdout, read=DIALECTS[platform]) is not None


@pytest.mark.parametrize("name", ["typemap.yaml", "functions.yaml"])
def test_render_refuses_a_platform_without_its_data(
    run_tool: Run, project: Path, name: str
) -> None:
    (project / "platforms" / "fabric" / name).unlink()
    result = run_tool(
        "harness", "sql", "render", str(project / MART_SQL), "--platform", "fabric", "--json"
    )
    assert result.returncode == 2
    assert name in json.loads(result.stdout)["error"]["message"]


def test_render_json_shape(run_tool: Run, examples: Path) -> None:
    result = run_tool(
        "harness", "sql", "render", str(examples / MART_SQL), "--platform", "snowflake", "--json"
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(payload) == {"file", "platform", "sql"}
    assert payload["file"] == MART_SQL
    assert payload["platform"] == "snowflake"
    assert f"'{ZONE}'" in payload["sql"]
    assert sqlglot.parse_one(payload["sql"], read="snowflake") is not None


def test_render_refuses_a_file_that_fails_the_check(run_tool: Run, project: Path) -> None:
    remove_zone(project)
    result = run_tool(
        "harness", "sql", "render", str(project / MART_SQL), "--platform", "databricks"
    )
    assert result.returncode == 1
    assert ZONE not in result.stdout


def test_render_of_an_unknown_platform_is_a_usage_error(run_tool: Run, examples: Path) -> None:
    result = run_tool(
        "harness", "sql", "render", str(examples / MART_SQL), "--platform", "oracle_db", "--json"
    )
    assert result.returncode == 2
    assert "oracle_db" in json.loads(result.stdout)["error"]["message"]


def test_render_of_an_unknown_file_is_a_usage_error(run_tool: Run, examples: Path) -> None:
    result = run_tool(
        "harness", "sql", "render", str(examples / "transforms/missing.sql"), "--platform", "duckdb"
    )
    assert result.returncode == 2


def test_render_needs_a_platform(run_tool: Run, examples: Path) -> None:
    result = run_tool("harness", "sql", "render", str(examples / MART_SQL))
    assert result.returncode == 2
