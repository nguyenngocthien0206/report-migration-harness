"""ClickHouse ClickPipes."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="clickpipes",
    layer="ingestion",
    target_status="stub",
    source_types=("database",),
)
