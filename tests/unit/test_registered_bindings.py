"""The registered set equals the table in SPEC 10, written out here by hand."""

from __future__ import annotations

import importlib.util

import pytest

from harness.core.registry import LAYERS, discover_bindings

FULL, RENDER, STUB = "full", "render_only", "stub"

# SPEC 10. Left out on purpose, because the spec gives them no name: platform auto-loaders,
# platform schedulers, platform API bindings, erasure executors, privacy, docs site.
EXPECTED: dict[str, dict[str, str]] = {
    "access_policy": {
        "sql_grants": FULL,
        "databricks_uc": RENDER,
        "fabric": RENDER,
        "snowflake": RENDER,
        "bigquery": RENDER,
        "clickhouse": RENDER,
    },
    "alerting": {
        "email": FULL,
        "slack": FULL,
        "webhook": FULL,
        "teams": STUB,
        "pagerduty": STUB,
    },
    "approvals": {"git": FULL, "jira": STUB, "servicenow": STUB},
    "break_store": {"file": FULL, "jira": STUB, "servicenow": STUB},
    "catalog": {"file": FULL, "datahub": RENDER, "openmetadata": STUB},
    "connectors": {"duckdb": FULL, "sqlalchemy": FULL, "adbc": RENDER},
    "delivery": {
        "local_file": FULL,
        "email": FULL,
        "object_storage": RENDER,
        "sftp": RENDER,
        "delta_sharing": STUB,
        "snowflake_share": STUB,
        "analytics_hub": STUB,
        "rest_api": STUB,
        "reverse_etl": STUB,
    },
    "extractors": {
        "sqlserver_object": FULL,
        "excel_workbook": FULL,
        "manual": FULL,
        "ssrs": STUB,
        "crystal": STUB,
        "oracle_reports": STUB,
        "bo": STUB,
        "cognos": STUB,
        "microstrategy": STUB,
        "access": STUB,
    },
    "infrastructure": {"local": FULL, "terraform": RENDER},
    "ingestion": {
        "sql_copy": FULL,
        "file_copy": FULL,
        "http_copy": FULL,
        "dlt": FULL,
        "lakeflow_connect": RENDER,
        "fabric_copy_job": RENDER,
        "openflow": STUB,
        "datastream": STUB,
        "clickpipes": STUB,
        "airbyte": STUB,
        "kafka": STUB,
        "event_hubs": STUB,
        "kinesis": STUB,
        "pubsub": STUB,
    },
    "lineage": {"openlineage_file": FULL, "openlineage_http": RENDER},
    "mdm": {},
    "monitoring": {
        "builtin": FULL,
        "soda": FULL,
        "platform_native": RENDER,
        "great_expectations": STUB,
    },
    "orchestration": {
        "local": FULL,
        "airflow": RENDER,
        "databricks_jobs": RENDER,
        "fabric_pipeline": RENDER,
        "dagster": STUB,
    },
    "report": {
        "excel": FULL,
        "evidence": FULL,
        "lightdash": RENDER,
        "superset": STUB,
        "metabase": STUB,
    },
    "secrets": {
        "env": FULL,
        "vault": STUB,
        "azure_key_vault": STUB,
        "aws_secrets_manager": STUB,
        "gcp_secret_manager": STUB,
    },
    "semantic": {"sql_views": FULL, "metricflow": FULL, "ossie": RENDER, "cube": STUB},
    "transform": {"plain_sql": FULL, "dbt": FULL, "sqlmesh": STUB},
}

SOURCE_TYPES: dict[str, set[str]] = {
    "sql_copy": {"database"},
    "file_copy": {"file"},
    "http_copy": {"api"},
    "dlt": {"database", "file", "api"},
    "lakeflow_connect": {"database"},
    "fabric_copy_job": {"database"},
    "openflow": {"database"},
    "datastream": {"database"},
    "clickpipes": {"database"},
    "airbyte": {"database"},
    "kafka": {"stream"},
    "event_hubs": {"stream"},
    "kinesis": {"stream"},
    "pubsub": {"stream"},
}


def test_layers_are_the_spec_layers() -> None:
    assert sorted(LAYERS) == sorted(EXPECTED)
    assert len(set(LAYERS)) == len(LAYERS)


@pytest.mark.parametrize("layer", sorted(EXPECTED))
def test_registered_bindings_equal_the_spec_table(layer: str) -> None:
    found = [(b.name, b.target_status) for b in discover_bindings() if b.layer == layer]
    assert found == sorted(EXPECTED[layer].items())


def test_no_binding_is_registered_outside_the_known_layers() -> None:
    assert {b.layer for b in discover_bindings()} <= set(EXPECTED)


def test_bindings_are_sorted_by_layer_and_name() -> None:
    keys = [(b.layer, b.name) for b in discover_bindings()]
    assert keys == sorted(keys)


def test_ingestion_bindings_declare_the_source_types_of_the_spec_rows() -> None:
    found = {b.name: set(b.source_types) for b in discover_bindings() if b.layer == "ingestion"}
    assert found == SOURCE_TYPES


def test_only_ingestion_bindings_declare_source_types() -> None:
    assert [b for b in discover_bindings() if b.layer != "ingestion" and b.source_types] == []


# Grows when a problem implements a binding.
IMPLEMENTED = [
    ("approvals", "git"),
    ("break_store", "file"),
    ("connectors", "duckdb"),
    ("connectors", "sqlalchemy"),
    ("extractors", "excel_workbook"),
    ("extractors", "manual"),
    ("extractors", "sqlserver_object"),
    ("ingestion", "dlt"),
    ("ingestion", "file_copy"),
    ("ingestion", "http_copy"),
    ("ingestion", "sql_copy"),
    ("report", "evidence"),
    ("report", "excel"),
    ("report", "lightdash"),
    ("secrets", "env"),
    ("semantic", "metricflow"),
    ("semantic", "ossie"),
    ("semantic", "sql_views"),
    ("transform", "dbt"),
    ("transform", "plain_sql"),
]


def test_only_bindings_with_code_are_reported_as_implemented() -> None:
    assert [(b.layer, b.name) for b in discover_bindings() if b.implemented] == IMPLEMENTED
    assert [(b.layer, b.name) for b in discover_bindings() if b.factory] == IMPLEMENTED


# Two-binding rule of SPEC 10 (D-023), checked on the plan: conformance proves it later.
@pytest.mark.parametrize(
    "layer",
    ["alerting", "connectors", "ingestion", "monitoring", "report", "semantic", "transform"],
)
def test_two_binding_layers_plan_at_least_two_full_bindings(layer: str) -> None:
    full = [b for b in discover_bindings() if b.layer == layer and b.target_status == FULL]
    assert len(full) >= 2


# SPEC 4.1 fixes these paths: `src/harness/bindings/<layer>/<name>`.
LAYOUT_LAYERS = ("catalog", "connectors", "ingestion", "orchestration", "semantic", "transform")


@pytest.mark.parametrize("layer", LAYOUT_LAYERS)
def test_binding_modules_live_where_the_spec_layout_says(layer: str) -> None:
    missing = [
        name
        for name in sorted(EXPECTED[layer])
        if importlib.util.find_spec(f"harness.bindings.{layer}.{name}") is None
    ]
    assert missing == []


@pytest.mark.parametrize("name", ["metricflow", "ossie", "sql_views"])
def test_semantic_bindings_satisfy_the_semantic_protocol(name: str) -> None:
    """Every implemented semantic binding has `render`, `validate` and `query` (spec-guardian)."""
    from harness.core.registry import load
    from harness.interfaces.protocols import SemanticBinding

    assert isinstance(load("semantic", name)(), SemanticBinding)
