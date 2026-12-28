"""Excel workbooks without macros."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="excel",
    layer="report",
    target_status="full",
    implemented=True,
    extra="excel",
    modules=("openpyxl",),
    factory="harness.bindings.report.excel.binding:ExcelBinding",
)
