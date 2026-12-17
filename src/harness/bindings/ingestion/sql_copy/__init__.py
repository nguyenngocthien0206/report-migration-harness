"""Built-in copy through connectors."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sql_copy",
    layer="ingestion",
    target_status="full",
    source_types=("database",),
)
