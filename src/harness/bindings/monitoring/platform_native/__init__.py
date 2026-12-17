"""Native monitoring of Databricks and Fabric."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="platform_native",
    layer="monitoring",
    target_status="render_only",
)
