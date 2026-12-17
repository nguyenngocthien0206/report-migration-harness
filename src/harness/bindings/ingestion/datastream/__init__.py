"""Google Cloud Datastream."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="datastream",
    layer="ingestion",
    target_status="stub",
    source_types=("database",),
)
