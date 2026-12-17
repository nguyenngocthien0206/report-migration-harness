"""OpenLineage events sent over HTTP."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="openlineage_http",
    layer="lineage",
    target_status="render_only",
)
