"""AWS Secrets Manager."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="aws_secrets_manager",
    layer="secrets",
    target_status="stub",
)
