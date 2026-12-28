"""`governance/policies/ai_usage.yaml`: which tools an agent may call and what it sees (26.3).

The policies count as they are on the base branch. A copy that was changed since can only make them
stricter, so nobody lifts the ceiling of the session they work in.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Literal

from pydantic import ValidationError

from harness.core.artifacts.governance import AiUsagePolicy, ClassificationPolicy
from harness.core.project import Project
from harness.errors import ConfigError, RefusedError

AI_USAGE = "governance/policies/ai_usage.yaml"
CLASSIFICATION = "governance/policies/classification.yaml"

# How a column is shown. `refuse`: the policy names no way to mask it, so it is not shown at all.
type Treatment = Literal["plain", "partial", "hash", "redact", "refuse"]
STRICTNESS: tuple[Treatment, ...] = ("plain", "partial", "hash", "redact", "refuse")


def strictest(*treatments: Treatment) -> Treatment:
    """Return the treatment that shows least."""
    return max(treatments, key=STRICTNESS.index)


@dataclass(frozen=True, slots=True)
class Policies:
    """The policies of one version of the project. A missing file is None."""

    ai_usage: AiUsagePolicy | None
    classification: ClassificationPolicy | None

    @classmethod
    def read(cls, project: Project) -> Policies:
        """Read both policies. One that is not valid stops everything."""
        return cls(
            _read(project, AI_USAGE, AiUsagePolicy),
            _read(project, CLASSIFICATION, ClassificationPolicy),
        )

    def treatment(self, level: str) -> Treatment:
        """Tell how a value of a level is shown to an agent."""
        levels = self.classification.levels if self.classification is not None else []
        names = [item.name for item in levels]
        if self.ai_usage is None or level not in names:
            return "refuse"
        ceiling = self.ai_usage.max_unmasked_classification
        above = ceiling not in names or names.index(level) > names.index(ceiling)
        if not above:
            return "plain"
        masking = levels[names.index(level)].masking
        return "refuse" if masking == "none" else masking


def _read[M: (AiUsagePolicy, ClassificationPolicy)](
    project: Project, path: str, model: type[M]
) -> M | None:
    artifact = project.artifacts.get(path)
    if artifact is None:
        return None
    try:
        return model.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{path} is not valid. Run: harness lint") from error


@dataclass(frozen=True, slots=True)
class Permissions:
    """What the policies of the working copy and of the base branch allow together."""

    versions: Sequence[Policies]
    env: str

    @classmethod
    def of(cls, working: Project, base: Project | None, env: str) -> Permissions:
        """Combine both versions. A policy that the base does not have yet counts as written."""
        now = Policies.read(working)
        if base is None:
            return cls((now,), env)
        before = Policies.read(base)
        merged = Policies(
            before.ai_usage or now.ai_usage, before.classification or now.classification
        )
        return cls((now, merged), env)

    def check_env(self) -> None:
        """Refuse an environment that agents may not work in."""
        for policies in self.versions:
            usage = policies.ai_usage
            if usage is not None and self.env not in usage.environments_allowed_for_agents:
                allowed = ", ".join(usage.environments_allowed_for_agents) or "none"
                raise RefusedError(
                    f"Agents may not work in `{self.env}`. {AI_USAGE} allows: {allowed}."
                )

    def allows(self, tool: str) -> bool:
        """Tell whether the policy lists a tool for this environment."""
        return all(
            policies.ai_usage is None
            or any(
                fnmatchcase(tool, pattern)
                for pattern in policies.ai_usage.mcp_tools_allowed_by_env.get(self.env, [])
            )
            for policies in self.versions
        )

    def check_data(self) -> None:
        """Refuse to read data when nobody decided what an agent may see."""
        for policies in self.versions:
            if policies.ai_usage is None:
                raise RefusedError(f"{AI_USAGE} is missing, so no agent may read data.")
            if policies.classification is None:
                raise RefusedError(f"{CLASSIFICATION} is missing, so no agent may read data.")

    def treatment(self, levels: Iterable[str], personal: bool) -> Treatment:
        """Tell how a column is shown, from every level that a contract gives it."""
        given = tuple(levels)
        found = [policies.treatment(level) for policies in self.versions for level in given]
        if personal and given:
            found.append("hash")
        return strictest(*found) if found else "refuse"

    def hides(self, levels: Iterable[str]) -> bool:
        """Tell whether a level is written masked. Without an AI usage policy, a mask decides."""
        for policies in self.versions:
            known = policies.classification.levels if policies.classification is not None else []
            masking = {item.name: item.masking for item in known}
            for level in levels:
                if masking.get(level, "none") != "none":
                    return True
                if policies.ai_usage is not None and policies.treatment(level) != "plain":
                    return True
        return False

    def highest(self, levels: Iterable[str]) -> str | None:
        """Return the most sensitive of some levels, None when none of them is known."""
        policy = self.versions[-1].classification
        names = [item.name for item in policy.levels] if policy is not None else []
        return max((level for level in levels if level in names), key=names.index, default=None)
