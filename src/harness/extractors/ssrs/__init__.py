"""SQL Server Reporting Services."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="ssrs",
    layer="extractors",
    target_status="stub",
)
