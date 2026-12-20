"""Built-in REST API loader."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="http_copy",
    layer="ingestion",
    target_status="full",
    implemented=True,
    source_types=("api",),
    factory="harness.bindings.ingestion.http_copy.binding:HttpCopy",
)
