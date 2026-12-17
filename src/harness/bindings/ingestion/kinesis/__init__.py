"""Amazon Kinesis."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="kinesis",
    layer="ingestion",
    target_status="stub",
    source_types=("stream",),
)
