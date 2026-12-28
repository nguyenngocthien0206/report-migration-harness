"""Lightdash charts and dashboards as code."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="lightdash",
    layer="report",
    target_status="render_only",
    implemented=True,
    factory="harness.bindings.report.lightdash.binding:LightdashBinding",
)
