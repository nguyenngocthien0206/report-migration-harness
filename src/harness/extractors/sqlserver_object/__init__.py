"""SQL Server views, procedures and functions, from scripts or from a server."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sqlserver_object",
    layer="extractors",
    target_status="full",
    implemented=True,
    factory="harness.extractors.sqlserver_object.extractor:SqlServerExtractor",
)
