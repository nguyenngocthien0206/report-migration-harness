"""Databricks Lakeflow Connect."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="lakeflow_connect",
    layer="ingestion",
    target_status="render_only",
    source_types=("database",),
)
