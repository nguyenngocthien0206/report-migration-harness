"""OpenLineage events written to files."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="openlineage_file",
    layer="lineage",
    target_status="full",
)
