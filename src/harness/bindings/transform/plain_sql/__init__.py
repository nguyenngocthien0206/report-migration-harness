"""Ordered SQL scripts per platform."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="plain_sql",
    layer="transform",
    target_status="full",
)
