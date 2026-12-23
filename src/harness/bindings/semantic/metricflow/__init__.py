"""MetricFlow semantic models."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="metricflow",
    layer="semantic",
    target_status="full",
    extra="metricflow",
    modules=("metricflow", "dbt.adapters.duckdb"),
    implemented=True,
    factory="harness.bindings.semantic.metricflow.binding:MetricFlowBinding",
)
