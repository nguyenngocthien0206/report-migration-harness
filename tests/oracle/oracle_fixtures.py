"""Workspaces of the oracle tests, read only. A test module binds the ones it uses by name:

    import oracle_fixtures

    built = oracle_fixtures.built
    demo = oracle_fixtures.demo

A `conftest.py` would clash with `tests/conftest.py` in mypy (one module name), so the fixtures
are bound per module, and pytest builds each workspace once per module that uses it.

- `built`: what `oracle_support.build_project` did, per step (extract per report, demo setup);
- `demo`: its root, after checking that every step worked. A test that changes files copies it
  with `copy_project` first.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from oracle_support import build_project, stop_demo


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """The demo project with 8 extracted migrations and the DuckDB legacy databases."""
    root = tmp_path_factory.mktemp("oracle") / "project"
    try:
        yield build_project(root)
    finally:
        if root.is_dir():
            stop_demo(root)


@pytest.fixture(scope="module")
def demo(built: dict[str, Any]) -> Path:
    setup = built["setup"]
    assert setup.code == 0, f"demo setup --no-docker gives {setup.code}: {setup.text}"
    root: Path = built["root"]
    return root
