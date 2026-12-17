"""Apache Kafka."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="kafka",
    layer="ingestion",
    target_status="stub",
    source_types=("stream",),
)
