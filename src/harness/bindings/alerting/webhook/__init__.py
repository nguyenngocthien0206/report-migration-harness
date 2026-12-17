"""Generic JSON webhook."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="webhook",
    layer="alerting",
    target_status="full",
)
