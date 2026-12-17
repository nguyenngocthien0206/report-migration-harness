"""Cloud object storage."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="object_storage",
    layer="delivery",
    target_status="render_only",
)
