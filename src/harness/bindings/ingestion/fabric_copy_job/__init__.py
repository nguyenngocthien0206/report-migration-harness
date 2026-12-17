"""Microsoft Fabric Copy job."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="fabric_copy_job",
    layer="ingestion",
    target_status="render_only",
    source_types=("database",),
)
