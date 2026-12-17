"""SQL Server views, procedures and functions."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="sqlserver_object",
    layer="extractors",
    target_status="full",
)
