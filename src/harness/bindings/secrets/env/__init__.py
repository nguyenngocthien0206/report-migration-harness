"""Environment variables."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="env",
    layer="secrets",
    target_status="full",
)
