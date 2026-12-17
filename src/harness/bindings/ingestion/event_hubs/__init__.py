"""Azure Event Hubs."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="event_hubs",
    layer="ingestion",
    target_status="stub",
    source_types=("stream",),
)
