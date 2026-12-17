"""Google Cloud Secret Manager."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="gcp_secret_manager",
    layer="secrets",
    target_status="stub",
)
