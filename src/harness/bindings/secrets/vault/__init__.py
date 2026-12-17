"""HashiCorp Vault."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="vault",
    layer="secrets",
    target_status="stub",
)
