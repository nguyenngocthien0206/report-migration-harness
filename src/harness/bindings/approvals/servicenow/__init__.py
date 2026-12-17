"""ServiceNow."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="servicenow",
    layer="approvals",
    target_status="stub",
)
