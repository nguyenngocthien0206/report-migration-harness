"""Runs the pipeline in order on this machine."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="local",
    layer="orchestration",
    target_status="full",
)
