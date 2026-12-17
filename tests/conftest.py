"""Shared fixtures. Nothing here touches the network or the working tree."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def pyproject() -> dict[str, Any]:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def run_tool() -> Callable[..., subprocess.CompletedProcess[str]]:
    """Run a console script of the current environment as a real subprocess."""

    def run(
        name: str, *args: str, cwd: Path = ROOT, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        # The script next to the interpreter, never another installation found on PATH.
        script = Path(sys.executable).parent / name
        assert script.exists(), f"console script '{name}' is not installed in {script.parent}"
        # A fixed wide terminal: rich would otherwise cut names in text tables.
        full_env = {**os.environ, "COLUMNS": "240", "NO_COLOR": "1", **(env or {})}
        return subprocess.run(
            [str(script), *args],
            cwd=cwd,
            env=full_env,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )

    return run


@pytest.fixture
def source_copy(tmp_path: Path) -> Path:
    """Copy `src/` and `pyproject.toml`, so that a test can break the code safely."""
    ignore = shutil.ignore_patterns("__pycache__", "*.egg-info")
    shutil.copytree(ROOT / "src", tmp_path / "src", ignore=ignore)
    shutil.copy(ROOT / "pyproject.toml", tmp_path / "pyproject.toml")
    return tmp_path
