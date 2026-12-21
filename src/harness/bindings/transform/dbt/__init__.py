"""Generated dbt project."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="dbt",
    layer="transform",
    target_status="full",
    implemented=True,
    extra="dbt",
    modules=("dbt", "dbt.adapters.duckdb"),
    factory="harness.bindings.transform.dbt.binding:DbtBinding",
)
