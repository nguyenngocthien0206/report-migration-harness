"""Google Cloud Pub/Sub."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="pubsub",
    layer="ingestion",
    target_status="stub",
    source_types=("stream",),
)
