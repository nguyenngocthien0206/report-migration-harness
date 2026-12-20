"""Built-in copy through connectors."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sql_copy",
    layer="ingestion",
    target_status="full",
    implemented=True,
    source_types=("database",),
    factory="harness.bindings.ingestion.sql_copy.binding:SqlCopy",
)
