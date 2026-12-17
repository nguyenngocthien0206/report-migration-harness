"""Slack incoming webhook."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="slack",
    layer="alerting",
    target_status="full",
)
