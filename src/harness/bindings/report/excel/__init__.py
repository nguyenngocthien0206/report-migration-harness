"""Excel workbooks without macros."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="excel",
    layer="report",
    target_status="full",
    extra="excel",
    modules=("openpyxl",),
)
