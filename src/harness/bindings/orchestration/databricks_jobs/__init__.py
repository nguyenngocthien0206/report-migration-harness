"""Databricks Jobs."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="databricks_jobs",
    layer="orchestration",
    target_status="render_only",
)
