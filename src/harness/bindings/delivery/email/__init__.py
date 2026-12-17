"""Email attachments."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="email",
    layer="delivery",
    target_status="full",
)
