"""SAP BusinessObjects."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="bo",
    layer="extractors",
    target_status="stub",
    approach=(
        "read data providers, the generated SQL and report variables through the "
        "BusinessObjects REST API, and the universe for object definitions."
    ),
)
