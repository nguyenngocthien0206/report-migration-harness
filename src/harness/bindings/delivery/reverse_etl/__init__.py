"""Reverse ETL."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="reverse_etl",
    layer="delivery",
    target_status="stub",
)
