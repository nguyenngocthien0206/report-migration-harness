"""DuckDB, the reference engine."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="duckdb",
    layer="connectors",
    target_status="full",
    implemented=True,
    extra="duckdb",
    modules=("duckdb",),
    factory="harness.bindings.connectors.duckdb.connector:DuckDbConnector",
)
