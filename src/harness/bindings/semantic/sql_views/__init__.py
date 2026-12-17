"""Metrics compiled to canonical SQL views."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sql_views",
    layer="semantic",
    target_status="full",
)
