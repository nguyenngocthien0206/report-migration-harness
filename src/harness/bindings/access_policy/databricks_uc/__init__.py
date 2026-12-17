"""Databricks Unity Catalog."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="databricks_uc",
    layer="access_policy",
    target_status="render_only",
)
