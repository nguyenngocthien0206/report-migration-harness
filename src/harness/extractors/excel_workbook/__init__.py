"""Excel workbooks. Macros are never run."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="excel_workbook",
    layer="extractors",
    target_status="full",
    extra="excel",
    modules=("openpyxl", "oletools"),
)
