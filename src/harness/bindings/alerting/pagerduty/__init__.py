"""PagerDuty."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="pagerduty",
    layer="alerting",
    target_status="stub",
)
