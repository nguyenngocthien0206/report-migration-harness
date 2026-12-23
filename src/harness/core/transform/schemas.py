"""Which binding builds, and the schemas it writes to."""

from __future__ import annotations

from dataclasses import dataclass

from harness.core.artifacts.config import ProjectConfig
from harness.errors import ConfigError


@dataclass(frozen=True, slots=True)
class Prefixes:
    """Schema prefixes of a sandbox: what transforms write, and the tables they read."""

    outputs: str
    tables: str


def default_binding(config: ProjectConfig, platform: str) -> str:
    """Return the transform binding that `harness.yaml` prefers on a platform."""
    layer = config.bindings.transform
    names = layer.by_platform.get(platform, layer.default)
    if not names:
        raise ConfigError("harness.yaml names no transform binding.")
    return names[0]


def schema_prefix(config: ProjectConfig, env: str, binding: str, platform: str) -> str:
    """Return the prefix of the schemas a binding writes to.

    The preferred binding writes to the schemas of the environment. Any other one writes to a
    sandbox of its own, so that both can be built and compared side by side.
    """
    environment = getattr(config.environments, env, None)
    if environment is None:
        raise ConfigError(f"Unknown environment `{env}`.")
    if binding == default_binding(config, platform):
        return str(environment.schema_prefix)
    return f"{config.sandbox.pattern.format(id_lower=binding.lower())}_"


def written_prefix(
    config: ProjectConfig, env: str, binding: str, platform: str, prefix: Prefixes | None
) -> str:
    """Return the prefix a run writes with: that of its sandbox, else that of the binding."""
    return prefix.outputs if prefix is not None else schema_prefix(config, env, binding, platform)
