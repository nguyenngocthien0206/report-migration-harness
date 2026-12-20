"""Reads secrets from environment variables."""

from __future__ import annotations

from collections.abc import Mapping

from harness.errors import ConfigError


class EnvSecrets:
    """A secret reference is the name of a variable."""

    name = "env"
    layer = "secrets"
    version = "0.1.0"

    def __init__(self, env: Mapping[str, str]) -> None:
        """Keep the environment."""
        self._env = env

    def resolve(self, secret_ref: str) -> str:
        """Return the secret. An empty variable counts as missing."""
        value = self._env.get(secret_ref, "")
        if not value:
            raise ConfigError(f"The environment variable {secret_ref} is not set.")
        return value
