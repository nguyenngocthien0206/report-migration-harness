"""Email over SMTP."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="email",
    layer="alerting",
    target_status="full",
)
