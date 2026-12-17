"""Loads `harness.yaml` and expands environment variables (SPEC 5.9)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.config import ProjectConfig
from harness.core.loading import DocumentError, load_document
from harness.core.project import CONFIG
from harness.errors import ConfigError

VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand(value: Any, env: Mapping[str, str]) -> Any:
    """Replace `${VAR}` and `${VAR:-default}` in text values. Empty variables count as unset."""

    def replace(match: re.Match[str]) -> str:
        name, default = match[1], match[2]
        found = env.get(name) or default
        if found is None:
            raise ConfigError(f"{CONFIG} uses `${{{name}}}`, but {name} is not set.")
        return found

    if isinstance(value, str):
        return VARIABLE.sub(replace, value)
    if isinstance(value, list):
        return [expand(item, env) for item in value]
    if isinstance(value, dict):
        return {key: expand(item, env) for key, item in value.items()}
    return value


def load_config(root: Path, env: Mapping[str, str]) -> ProjectConfig:
    """Return the configuration of a project, or explain what is wrong with it."""
    path = root / CONFIG
    if not path.is_file():
        raise ConfigError(f"{path} does not exist.")
    try:
        data = expand(load_document(path).data, env)
        return ProjectConfig.model_validate_json(json.dumps(data), strict=True)
    except DocumentError as error:
        raise ConfigError(f"{path}: {error}") from error
    except ValidationError as error:
        problems = "; ".join(
            f"`{'.'.join(map(str, item['loc']))}`: {item['msg']}"
            for item in error.errors(include_url=False)
        )
        raise ConfigError(f"{path}: {problems}. Run: harness lint {path}") from error
