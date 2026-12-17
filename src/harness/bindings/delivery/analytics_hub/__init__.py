"""BigQuery Analytics Hub."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="analytics_hub",
    layer="delivery",
    target_status="stub",
)
