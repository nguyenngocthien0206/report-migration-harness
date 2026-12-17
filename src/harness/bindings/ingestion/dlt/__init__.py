"""dlt pipelines for databases, files and REST APIs."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="dlt",
    layer="ingestion",
    target_status="full",
    extra="dlt",
    modules=("dlt",),
    source_types=("database", "file", "api"),
)
