"""Microsoft Fabric pipelines."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="fabric_pipeline",
    layer="orchestration",
    target_status="render_only",
)
