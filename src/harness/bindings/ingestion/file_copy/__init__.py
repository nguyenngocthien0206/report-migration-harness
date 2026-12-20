"""Built-in file loader."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="file_copy",
    layer="ingestion",
    target_status="full",
    implemented=True,
    source_types=("file",),
    factory="harness.bindings.ingestion.file_copy.binding:FileCopy",
    landing_columns=("_source_file", "_source_checksum"),
)
