"""REST API."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="rest_api",
    layer="delivery",
    target_status="stub",
)
