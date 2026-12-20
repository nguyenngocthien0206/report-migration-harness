"""Environment variables."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="env",
    layer="secrets",
    target_status="full",
    implemented=True,
    factory="harness.bindings.secrets.env.resolver:EnvSecrets",
)
