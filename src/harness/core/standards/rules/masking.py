"""SEC-001: what the MCP server shows is masked as the policies ask."""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.agent.canary import leaks
from harness.core.agent.policy import AI_USAGE, CLASSIFICATION, Policies
from harness.core.artifacts.knowledge import Rule
from harness.core.standards.registry import Context, Hit, at, rule
from harness.errors import ConfigError


@rule("SEC-001")
def masked_output(context: Context, _: Rule) -> Iterator[Hit]:
    """Check the ceiling and the masking of every level above it, then try it with made-up values.

    Without an `ai_usage` policy the server refuses every data tool, so there is nothing to mask.
    """
    artifacts = context.project.artifacts
    try:
        policies = Policies.read(context.project)
    except ConfigError:
        return  # `harness lint` reports the policy
    if policies.ai_usage is None or policies.classification is None:
        return
    ceiling = policies.ai_usage.max_unmasked_classification
    names = [level.name for level in policies.classification.levels]
    if ceiling not in names:
        place = at(artifacts[AI_USAGE], ("max_unmasked_classification",))
        detail = f"The ceiling `{ceiling}` is no level of {CLASSIFICATION}."
        yield Hit(place, {"detail": detail})
        return
    for number, name in enumerate(names):
        if policies.treatment(name) == "refuse":
            detail = f"`{name}` is above the ceiling `{ceiling}`, but nothing masks it."
            yield Hit(at(artifacts[CLASSIFICATION], ("levels", number)), {"detail": detail})
    for name in leaks(policies):
        detail = f"A made-up value of level {name} got through the masking of the MCP server."
        yield Hit(at(artifacts[AI_USAGE]), {"detail": detail})
