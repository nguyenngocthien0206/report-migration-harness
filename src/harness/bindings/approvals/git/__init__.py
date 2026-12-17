"""Sign-off files in Git."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="git",
    layer="approvals",
    target_status="full",
)
