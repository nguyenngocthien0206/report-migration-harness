"""Snowflake shares."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="snowflake_share",
    layer="delivery",
    target_status="stub",
)
