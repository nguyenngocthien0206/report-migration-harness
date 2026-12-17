"""DuckDB, the reference engine."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="duckdb",
    layer="connectors",
    target_status="full",
    extra="duckdb",
    modules=("duckdb",),
)
