"""Harness modes (SPEC 16.4, D-043). Only a human changes them; the hooks read them the same way."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

LOCAL_SETTINGS = Path(".claude") / "settings.local.json"


def setting(root: Path, name: str, env: Mapping[str, str]) -> str:
    """Return a mode variable: from the environment, else from the local settings file."""
    if name in env:
        return env[name]
    try:
        data = json.loads((root / LOCAL_SETTINGS).read_text(encoding="utf-8"))
        value = data["env"][name]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return value if isinstance(value, str) else ""


def is_build(root: Path, env: Mapping[str, str]) -> bool:
    """Tell whether demo oracles may be edited. Anything but `build` means runtime."""
    return setting(root, "HARNESS_MODE", env) == "build"
