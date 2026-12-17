"""Terraform HCL."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="terraform",
    layer="infrastructure",
    target_status="render_only",
)
