"""Breaks kept as JSON lines files."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="file",
    layer="break_store",
    target_status="full",
    implemented=True,
    factory="harness.bindings.break_store.file.store:FileBreakStore",
)
