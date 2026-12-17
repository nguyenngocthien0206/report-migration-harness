"""Snowflake Openflow."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="openflow",
    layer="ingestion",
    target_status="stub",
    source_types=("database",),
)
