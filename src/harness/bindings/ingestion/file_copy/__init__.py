"""Built-in file loader."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="file_copy",
    layer="ingestion",
    target_status="full",
    source_types=("file",),
)
