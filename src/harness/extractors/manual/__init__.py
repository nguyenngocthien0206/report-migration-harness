"""Validates bundles prepared by hand."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="manual",
    layer="extractors",
    target_status="full",
    implemented=True,
    factory="harness.extractors.manual.extractor:ManualExtractor",
)
