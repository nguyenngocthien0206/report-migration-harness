"""Policies emulated on the reference engine."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sql_grants",
    layer="access_policy",
    target_status="full",
)
