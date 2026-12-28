"""Solved when: tool syntax in canonical SQL fails (NEU-001), also in other neutral artifacts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MIGRATION = "migrations/RET-001-monthly-net-revenue"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
MART_TRANSFORM = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
INGEST = "ingestion/salesdb/sales_order.ingest.yaml"
PIPELINE = "pipelines/retail_daily.pipeline.yaml"
DELIVERY = "deliveries/ret_001_monthly_excel.delivery.yaml"
REPORT = "reports/retail/monthly_net_revenue.report.yaml"
RECON = "reconciliations/retail/finance_close.recon.yaml"
METRIC = "packs/retail-ecommerce/metrics/net_revenue.yaml"
CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"


@pytest.mark.parametrize(
    "relation",
    [
        "{{ ref('orders') }}",
        "{{ref('orders')}}",
        "{{ source('salesdb', 'sales_order') }}",
        "{{ target_schema }}.orders",
        "{{- orders -}}",
        "{% if full_refresh %}orders{% endif %}",
        "{%- set x = 1 -%} orders",
        "orders {# a template comment #}",
        "ref('orders')",
        "ref ( 'orders' )",
        "REF('orders')",
        'Ref("orders")',
        "source('salesdb', 'sales_order')",
        "source  ('salesdb', 'sales_order')",
        "SOURCE('salesdb', 'sales_order')",
        "orders -- {{ ref('orders') }}",  # a template engine also renders comments
        "orders where region_code = '{{ region }}' or 1 = 1 -- rest:",
        # Naive removal of comments and strings would hide these calls.
        "(select '--' as dashes, * from ref('orders'))",
        "(select '/*' as a, * from ref('orders')) -- */",
        "(select 'it''s' as a, * from ref('orders'))",
        "orders /* don't */ join ref('regions') on true -- isn't",
    ],
)
def test_tool_syntax_in_canonical_sql_is_reported(
    edit: Edit, expect_finding: Expect, relation: str
) -> None:
    line = edit(MART_SQL, "from orders\n", f"from {relation}\n")
    assert line == 8
    expect_finding(MART_SQL, "NEU-001", line=line)


def test_tool_syntax_in_staging_sql_is_reported(edit: Edit, expect_finding: Expect) -> None:
    line = edit(STAGING_SQL, "from sales_order", "from {{ source('salesdb', 'sales_order') }}")
    expect_finding(STAGING_SQL, "NEU-001", line=line)


def test_every_line_with_tool_syntax_is_reported(project: Path, edit: Edit) -> None:
    from harness.core.lint import lint

    edit(MART_SQL, "region_code as region", "{{ region }} as region")
    edit(MART_SQL, "from orders\n", "from ref('orders')\n")
    found = {f.location for f in lint(project).findings if f.rule == "NEU-001"}
    assert found == {f"{MART_SQL}:5", f"{MART_SQL}:8"}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("from orders\n", "from orders -- was ref('orders')\n"),
        ("from orders\n", "from orders /* was\n  source('salesdb', 'sales_order') */\n"),
        ("<> 'cancelled'", "<> 'ref(1)'"),
        ("<> 'cancelled'", "<> 'it''s source(1)'"),
        ("region_code as region,", "source as region,"),
        ("region_code as region,", "orders.source as region,"),
        ("region_code as region,", "(source) as region,"),
        ("region_code as region,", "max(ref) as region,"),
        ("region_code as region,", "cross_ref(region_code) as region,"),  # another name
        ("region_code as region,", "data_source(region_code) as region,"),
        ("<> 'cancelled'", "<> '{status}'"),  # single braces are no template
    ],
)
def test_harmless_sql_is_not_reported(project: Path, edit: Edit, old: str, new: str) -> None:
    from harness.core.lint import lint

    edit(MART_SQL, old, new)
    # Only tool syntax: unknown functions such as `cross_ref` are NEU-002 (test_sql_check.py).
    assert [f for f in lint(project).findings if f.rule == "NEU-001"] == []


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        (RECON, "report_month = '2026-02'", "report_month = '{{ month }}'"),
        (METRIC, "status <> 'cancelled'", "{{ Dimension('order__status') }} <> 'cancelled'"),
        (METRIC, "gross_amount_incl_tax / (1 + tax_rate)", "{% raw %}gross_amount{% endraw %}"),
        (DELIVERY, "Doanh thu theo thang {to_month}.xlsx", "Doanh thu {{ to_month }}.xlsx"),
        (MART_TRANSFORM, "by month and region (replaces", "from ref('orders') (replaces"),
        (
            f"{MIGRATION}/migration.yaml",
            "legacy_filter: \"ReportMonth = '2026-02'\"",
            "legacy_filter: \"ReportMonth = '{{ month }}'\"",
        ),
        (PIPELINE, "Hourly ingestion of", "Hourly {#note#} ingestion of"),
        (INGEST, "Hourly incremental copy", "source('salesdb', 'sales_order') copy"),
        (INGEST, "Hourly incremental copy", 'copy of ref ( "orders" )'),
        (CONTRACT, "property: harness.regulatory", "property: dbt.materialized"),
    ],
)
def test_tool_syntax_in_yaml_text_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str
) -> None:
    expect_finding(file, "NEU-001", line=edit(file, old, new))


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        (
            REPORT,
            "from monthly_net_revenue\n      where",
            "from {{ ref('monthly_net_revenue') }}\n      where",
        ),
        (CONTRACT, "from ${table}\n", "from {{ table }}\n"),
    ],
)
def test_tool_syntax_in_multi_line_yaml_text_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str
) -> None:
    edit(file, old, new)
    expect_finding(file, "NEU-001")


@pytest.mark.parametrize(
    ("file", "old", "new", "tool"),
    [
        (MART_TRANSFORM, "binding_hints:\n", "dbt: {tags: [retail]}\nbinding_hints:\n", "dbt"),
        (INGEST, "binding_hints: ", "dlt: {write_disposition: merge}\nbinding_hints: ", "dlt"),
        (PIPELINE, "binding_hints: {}", "airflow: {pool: retail}\nbinding_hints: {}", "airflow"),
        (DELIVERY, "format: {type: xlsx}", "format: {type: xlsx, airflow: {pool: a}}", "airflow"),
    ],
)
def test_tool_key_outside_binding_hints_is_reported(
    edit: Edit, expect_finding: Expect, file: str, old: str, new: str, tool: str
) -> None:
    expect_finding(file, "NEU-001", tool, "binding_hints", line=edit(file, old, new))


@pytest.mark.parametrize(
    ("file", "old", "new"),
    [
        # Binding hints are the one place for tool settings.
        (MART_TRANSFORM, "{tags: [retail, ret_001]}", "{tags: [\"{{ var('tag') }}\"]}"),
        (MART_TRANSFORM, "# transforms/mart", "# {{ ref('orders') }} transforms/mart"),
        (PIPELINE, "Hourly ingestion of SalesDB", "Hourly dbt source ingestion of SalesDB"),
        (PIPELINE, "Hourly ingestion of SalesDB", "Hourly ingestion of all source(s)"),
        (
            f"{MIGRATION}/legacy/vw_ExportMonthlyRevenue.sql",
            "FROM dbo.SalesOrder",
            "FROM {{ x }}.SalesOrder",
        ),
        (f"{MIGRATION}/evidence/summary.json", "0 differences", "{{ 0 }} ref('x') differences"),
        (
            "packs/retail-ecommerce/binding_templates/metricflow/orders.yml",
            "agg: count,",
            "agg: \"{% if x %}ref('a'){% endif %}\",",
        ),
    ],
)
def test_places_where_tool_syntax_is_allowed(
    project: Path, edit: Edit, file: str, old: str, new: str
) -> None:
    from harness.core.lint import lint

    edit(file, old, new)
    assert [f for f in lint(project).findings if f.rule == "NEU-001"] == []
