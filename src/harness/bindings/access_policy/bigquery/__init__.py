"""BigQuery."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="bigquery",
    layer="access_policy",
    target_status="render_only",
)
