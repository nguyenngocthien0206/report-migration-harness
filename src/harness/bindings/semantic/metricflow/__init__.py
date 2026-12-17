"""MetricFlow semantic models."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="metricflow",
    layer="semantic",
    target_status="full",
    extra="metricflow",
    modules=("metricflow",),
)
