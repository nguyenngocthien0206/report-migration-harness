"""Dagster."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="dagster",
    layer="orchestration",
    target_status="stub",
)
