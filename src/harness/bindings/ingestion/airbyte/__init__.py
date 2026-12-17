"""Airbyte."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="airbyte",
    layer="ingestion",
    target_status="stub",
    source_types=("database",),
)
