"""Metrics compiled to canonical SQL views."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sql_views",
    layer="semantic",
    target_status="full",
    implemented=True,
    factory="harness.bindings.semantic.sql_views.binding:SqlViewsBinding",
)
