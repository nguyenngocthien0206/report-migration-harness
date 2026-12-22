"""Excel workbooks. Macros are never run."""

from harness.extractors.excel_workbook.naming import slug_of
from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="excel_workbook",
    layer="extractors",
    target_status="full",
    implemented=True,
    extra="excel",
    modules=("olefile", "openpyxl"),
    factory="harness.extractors.excel_workbook.extractor:WorkbookExtractor",
)

__all__ = ["BINDING", "slug_of"]
