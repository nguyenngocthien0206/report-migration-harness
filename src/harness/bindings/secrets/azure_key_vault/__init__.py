"""Azure Key Vault."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="azure_key_vault",
    layer="secrets",
    target_status="stub",
)
