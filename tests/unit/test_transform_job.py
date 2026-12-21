"""A transform compiled into a job: relations, columns and inputs per binding (SPEC 5.6, 7, 10).

Expected relations and types are written by hand from the rules: `<schema_prefix><schema>` for the
first binding of `harness.yaml`, `sbx_<binding>_<schema>` for another one; DuckDB types through
`platforms/duckdb/typemap.yaml`, with precision and scale from a decimal `physicalType`.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from harness.core.config import load_config
from harness.core.project import Project
from harness.errors import ConfigError

ROOT = Path(__file__).resolve().parents[2]
STAGING = "tr.staging.sales.stg_salesdb__sales_order"
MART = "tr.mart.retail.monthly_net_revenue"
LANDING = "dev_landing_salesdb.sales_order"
STAGING_COLUMNS = [
    ("order_id", "BIGINT"),
    ("ordered_at", "TIMESTAMP"),
    ("order_date", "DATE"),
    ("region_code", "VARCHAR"),
    ("customer_id", "BIGINT"),
    ("gross_amount", "DECIMAL(18,2)"),
    ("order_status", "VARCHAR"),
    ("is_deleted", "BOOLEAN"),
]
MART_COLUMNS = [
    ("report_month", "VARCHAR"),
    ("region", "VARCHAR"),
    ("net_revenue", "DECIMAL(38,6)"),
    ("order_count", "BIGINT"),
]


def compile_job(transform_id: str, **options: Any) -> Any:
    module = importlib.import_module("harness.core.transform.job")
    return module.compile_job(Project.load(ROOT), load_config(ROOT, {}), transform_id, **options)


def columns(job: Any) -> list[tuple[str, str]]:
    return [(column.name, column.type.replace(" ", "").upper()) for column in job.columns]


def test_the_default_binding_builds_into_the_dev_schemas() -> None:
    job = compile_job(MART)
    assert job.id == MART
    assert job.relation == "dev_marts.mart_monthly_net_revenue"
    assert relations(job) == {"orders": "dev_staging.stg_salesdb__sales_order"}


def test_another_binding_builds_into_its_sandbox_but_reads_the_same_landing() -> None:
    mart = compile_job(MART, binding="dbt")
    assert mart.relation == "sbx_dbt_marts.mart_monthly_net_revenue"
    assert relations(mart) == {"orders": "sbx_dbt_staging.stg_salesdb__sales_order"}
    staging = compile_job(STAGING, binding="dbt")
    assert staging.relation == "sbx_dbt_staging.stg_salesdb__sales_order"
    assert relations(staging) == {"sales_order": LANDING}


def test_naming_the_default_binding_changes_nothing() -> None:
    assert compile_job(MART, binding="plain_sql").relation == compile_job(MART).relation


def test_a_landing_input_is_its_landing_table() -> None:
    job = compile_job(STAGING)
    assert job.relation == "dev_staging.stg_salesdb__sales_order"
    assert relations(job) == {"sales_order": LANDING}


def test_columns_follow_the_contract_through_the_typemap() -> None:
    staging, mart = compile_job(STAGING), compile_job(MART)
    assert columns(staging) == STAGING_COLUMNS
    assert columns(mart) == MART_COLUMNS
    assert all(column.nullable is False for column in [*staging.columns, *mart.columns])


def test_grain_and_materialization_come_from_the_spec() -> None:
    staging, mart = compile_job(STAGING), compile_job(MART)
    assert (list(staging.grain), staging.materialization) == (["order_id"], "view")
    assert (list(mart.grain), mart.materialization) == (["report_month", "region"], "table")
    assert staging.incremental is None
    assert mart.incremental is None


def test_the_job_is_plain_data() -> None:
    """Bindings get the job as a mapping; it must survive JSON both ways."""
    job = compile_job(MART)
    data = job.model_dump(mode="json")
    assert type(job).model_validate(data) == job


def test_an_unknown_environment_is_refused() -> None:
    with pytest.raises(ConfigError):
        compile_job(MART, env="qa")


def relations(job: Any) -> dict[str, str]:
    """Input alias to relation.

    The interface says a mapping of alias to relation; a list of objects with `alias` and
    `relation` says the same, so both are read.
    """
    found = job.inputs
    if isinstance(found, dict):
        return {alias: v if isinstance(v, str) else v.relation for alias, v in found.items()}
    return {item.alias: item.relation for item in found}
