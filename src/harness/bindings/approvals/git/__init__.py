"""Sign-off records in Git, and the GitHub reviews that back them in profile `enterprise`."""

from harness.interfaces import BindingInfo

BINDING = BindingInfo(
    name="git",
    layer="approvals",
    target_status="full",
    implemented=True,
    factory="harness.bindings.approvals.git.github:GitHubForge",
)
