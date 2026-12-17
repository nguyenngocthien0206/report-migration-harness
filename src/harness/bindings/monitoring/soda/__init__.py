"""Soda Core."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="soda",
    layer="monitoring",
    target_status="full",
    extra="soda",
    modules=("soda_core", "soda_duckdb"),
)
