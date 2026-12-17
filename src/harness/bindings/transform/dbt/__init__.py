"""Generated dbt project."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="dbt",
    layer="transform",
    target_status="full",
    extra="dbt",
    modules=("dbt",),
)
