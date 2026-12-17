"""Built-in REST API loader."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="http_copy",
    layer="ingestion",
    target_status="full",
    source_types=("api",),
)
