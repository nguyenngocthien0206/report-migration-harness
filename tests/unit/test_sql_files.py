"""`check_file`, `render_file` and `harness lint` on a copy of the example project (SPEC 7, D-047).

Solved when (canonical-sql): a mart whose SQL uses `:business_timezone` while its output contract
declares no `harness.businessTimezone` fails the check; the rendered SQL holds the declared zone
as a literal. The target contract is an approved oracle in the example, so changing it also
raises V2/oracle in lint: lint results are filtered by rule.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import sqlglot
from ruamel.yaml import YAML
from sqlglot import exp

from harness.core.lint import lint
from harness.core.project import Project
from harness.core.sql import check_file, render_file
from harness.errors import CheckFailedError, ConfigError

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

TARGET = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
MART = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
CATALOG = "platforms/_canonical/functions.yaml"
ZONE = "Asia/Ho_Chi_Minh"


def rewrite(root: Path, file: str, change: Callable[[Any], None]) -> None:
    """Change a YAML file through its data, keeping the rest as written."""
    yaml = YAML()
    path = root / file
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def set_zone(root: Path, zone: str | None) -> None:
    """Set or remove `harness.businessTimezone` of the target contract."""

    def change(data: Any) -> None:
        entries = data["customProperties"]
        kept = [e for e in entries if e["property"] != "harness.businessTimezone"]
        entries.clear()
        entries.extend(kept)
        if zone is not None:
            entries.append({"property": "harness.businessTimezone", "value": zone})

    rewrite(root, TARGET, change)


def tables(sql: str, dialect: str) -> list[tuple[str, str, str]]:
    tree = sqlglot.parse_one(sql, read=dialect)
    return sorted((t.catalog, t.db, t.name) for t in tree.find_all(exp.Table))


def problems(findings: list[Any], *texts: str) -> list[Any]:
    return [f for f in findings if all(t in f"{f.message}\n{f.hint}" for t in texts)]


# --- check_file -------------------------------------------------------------------------------


@pytest.mark.parametrize("file", [STAGING_SQL, MART_SQL])
def test_example_sql_files_pass(examples: Path, file: str) -> None:
    assert check_file(Project.load(examples), file) == []


def test_mart_fails_when_its_contract_declares_no_business_timezone(project: Path) -> None:
    set_zone(project, None)
    findings = check_file(Project.load(project), MART_SQL)
    found = problems(findings, "business_timezone", "harness.businessTimezone")
    assert found, findings
    assert all(f.rule == "NEU-002" and f.severity == "error" for f in found)
    # The first use of the parameter in the example mart is on line 4.
    assert f"{MART_SQL}:4" in [f.location for f in found]


def test_zone_in_harness_yaml_does_not_replace_the_contract(project: Path, edit: Edit) -> None:
    # D-047: business.timezone only proposes a value for new contracts.
    set_zone(project, None)
    edit("harness.yaml", "timezone: Asia/Ho_Chi_Minh", "timezone: Europe/Berlin")
    assert problems(check_file(Project.load(project), MART_SQL), "harness.businessTimezone")


def test_transform_that_declares_business_timezone_fails(project: Path, edit: Edit) -> None:
    edit(MART, "parameters: {}", "parameters: {business_timezone: {type: string}}")
    findings = check_file(Project.load(project), MART_SQL)
    assert problems(findings, "business_timezone"), findings


def test_function_unsupported_on_an_enabled_platform_fails(project: Path, edit: Edit) -> None:
    def mark(data: Any) -> None:
        entry = next(f for f in data["functions"] if f["name"] == "to_local")
        entry["unsupported_on"] = ["fabric"]

    rewrite(project, CATALOG, mark)
    findings = check_file(Project.load(project), MART_SQL)
    assert problems(findings, "to_local", "fabric"), findings
    # The project's own platforms.enabled decides.
    edit(
        "harness.yaml",
        "enabled: [duckdb, databricks, fabric, snowflake, bigquery, clickhouse]",
        "enabled: [duckdb, databricks, snowflake, bigquery, clickhouse]",
    )
    assert check_file(Project.load(project), MART_SQL) == []


def test_vendor_function_in_the_mart_fails_with_the_canonical_hint(
    project: Path, edit: Edit
) -> None:
    line = edit(MART_SQL, "region_code as region,", "ifnull(region_code, 'none') as region,")
    found = check_file(Project.load(project), MART_SQL)
    assert [f.location for f in found if "ifnull" in f.message.lower()] == [f"{MART_SQL}:{line}"]
    assert any("coalesce" in f.hint for f in found)


def test_input_alias_comes_from_the_transform(project: Path, edit: Edit) -> None:
    edit(MART_SQL, "from orders", "from stg_salesdb__sales_order")
    found = check_file(Project.load(project), MART_SQL)
    assert problems(found, "stg_salesdb__sales_order"), found


def test_staging_may_select_star_and_the_mart_may_not(project: Path, edit: Edit) -> None:
    edit(STAGING_SQL, "    order_id,\n", "    *,\n")
    assert check_file(Project.load(project), STAGING_SQL) == []
    edit(MART_SQL, "    region_code as region,\n", "    *,\n")
    assert check_file(Project.load(project), MART_SQL) != []


def test_a_sql_file_that_no_transform_names_is_refused(project: Path) -> None:
    orphan = "transforms/mart/retail/orphan.sql"
    (project / orphan).write_text("select order_id from orders\n", encoding="utf-8")
    loaded = Project.load(project)
    with pytest.raises(ConfigError, match=r"orphan\.sql"):
        check_file(loaded, orphan)
    with pytest.raises(ConfigError, match=r"orphan\.sql"):
        render_file(loaded, orphan, "duckdb")


# --- render_file ------------------------------------------------------------------------------


def test_rendered_mart_holds_the_declared_zone_as_a_literal(examples: Path) -> None:
    sql = render_file(Project.load(examples), MART_SQL, "databricks")
    assert f"'{ZONE}'" in sql
    assert "business_timezone" not in sql
    assert sqlglot.parse_one(sql, read="databricks") is not None


def test_rendered_zone_follows_the_contract(project: Path, edit: Edit) -> None:
    set_zone(project, "Europe/Berlin")
    # Changing harness.yaml must not move an approved report (D-047).
    edit("harness.yaml", "timezone: Asia/Ho_Chi_Minh", "timezone: America/New_York")
    sql = render_file(Project.load(project), MART_SQL, "snowflake")
    assert "'Europe/Berlin'" in sql
    assert ZONE not in sql and "America/New_York" not in sql


def test_render_refuses_a_file_that_fails_the_check(project: Path) -> None:
    set_zone(project, None)
    with pytest.raises(CheckFailedError):
        render_file(Project.load(project), MART_SQL, "databricks")


def test_render_refuses_an_unknown_platform(examples: Path) -> None:
    with pytest.raises(ConfigError, match="oracle_db"):
        render_file(Project.load(examples), MART_SQL, "oracle_db")


def test_render_uses_the_relation_of_the_input_contract_server(examples: Path) -> None:
    # land.sales.sales_order has a databricks server: catalog dev, schema landing_salesdb.
    sql = render_file(Project.load(examples), STAGING_SQL, "databricks")
    assert tables(sql, "databricks") == [("dev", "landing_salesdb", "sales_order")]


def test_render_finds_a_custom_server_by_harness_platform(examples: Path) -> None:
    # The fabric server has `type: custom` and `harness.platform: fabric` (D-045).
    sql = render_file(Project.load(examples), STAGING_SQL, "fabric")
    assert tables(sql, "fabric") == [("lh_landing", "landing_salesdb", "sales_order")]


def test_render_keeps_the_alias_when_the_input_has_no_server(examples: Path) -> None:
    # in.sales.orders declares no server; land.sales.sales_order has none for snowflake.
    assert tables(render_file(Project.load(examples), MART_SQL, "databricks"), "databricks") == [
        ("", "", "orders")
    ]
    staging = render_file(Project.load(examples), STAGING_SQL, "snowflake")
    assert tables(staging, "snowflake") == [("", "", "sales_order")]


def test_render_applies_the_platform_overrides_of_the_project(project: Path) -> None:
    (project / "platforms/snowflake/functions.yaml").write_text(
        "platform: snowflake\nversion: 0.1.0\nfunctions:\n  trim: 'BTRIM_SYNTHETIC({0})'\n",
        encoding="utf-8",
    )
    sql = render_file(Project.load(project), STAGING_SQL, "snowflake")
    assert "btrim_synthetic(region_code)" in sql.lower()
    # Overrides of one platform never leak into another.
    assert "btrim_synthetic" not in render_file(Project.load(project), STAGING_SQL, "bigquery")


# --- harness lint ------------------------------------------------------------------------------


def test_lint_reports_neu_002_for_a_vendor_function(
    project: Path, edit: Edit, expect_finding: Expect
) -> None:
    line = edit(MART_SQL, "region_code as region,", "ifnull(region_code, 'none') as region,")
    expect_finding(MART_SQL, "NEU-002", "ifnull", "coalesce", line=line)


def test_lint_reports_neu_002_when_the_contract_loses_its_zone(
    project: Path, expect_finding: Expect
) -> None:
    set_zone(project, None)
    expect_finding(MART_SQL, "NEU-002", "harness.businessTimezone")


def test_lint_has_no_neu_002_on_the_example(examples: Path) -> None:
    assert [f for f in lint(examples).findings if f.rule == "NEU-002"] == []


def test_column_types_come_from_the_input_contract(project: Path, edit: Edit) -> None:
    edit(MART_SQL, "    and not is_deleted", "    and not is_deleted and ordered_at > '2026-01-01'")
    found = check_file(Project.load(project), MART_SQL)
    assert problems(found, "compares a timestamp with text"), found
