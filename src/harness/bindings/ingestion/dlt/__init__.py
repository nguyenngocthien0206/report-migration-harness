"""dlt pipelines for databases, files and REST APIs."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="dlt",
    layer="ingestion",
    target_status="full",
    implemented=True,
    extra="dlt",
    modules=("dlt",),
    source_types=("database", "file", "api"),
    factory="harness.bindings.ingestion.dlt.binding:DltBinding",
    landing_columns=("_dlt_load_id", "_dlt_id", "_source_file", "_source_checksum"),
)
