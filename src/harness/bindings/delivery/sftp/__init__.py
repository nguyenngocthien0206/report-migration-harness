"""SFTP."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sftp",
    layer="delivery",
    target_status="render_only",
)
