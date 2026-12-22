"""Workspaces of the workbook tests, read only. A test module binds the ones it uses by name:

    import workbook_fixtures

    scanned = workbook_fixtures.scanned

A `conftest.py` would clash with `tests/conftest.py` in mypy (one module name), so the fixtures
are bound per module, and pytest builds each workspace once per module that uses it.

- `scanned`: the demo estate after `inventory scan --workbooks inventory/sources/workbooks`;
- `standalone`: what `harness workbook extract <file>` printed and wrote, in a copy of `scanned`;
- `extracted`: a copy of `scanned` with the 8 migrations scaffolded and `harness extract` run.

A test that changes files copies the workspace first. Results are kept per report, so one failing
workbook fails only its own tests.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from workbook_support import (
    FILES,
    FOLDER,
    SLUGS,
    Done,
    base_project,
    harness,
    load,
    scaffold,
    scan,
)


@pytest.fixture(scope="module")
def scanned_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Done]:
    """The demo estate scanned with its workbooks, and what the scan printed."""
    root = base_project(tmp_path_factory.mktemp("wb-scanned") / "project")
    return root, scan(root)


@pytest.fixture(scope="module")
def scanned(scanned_run: tuple[Path, Done]) -> Path:
    root, done = scanned_run
    assert done.code == 0, f"scan with workbooks gives {done.code}: {done.text}"
    return root


@pytest.fixture(scope="module")
def standalone(scanned: Path, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """`harness workbook extract <file> --out <dir>` for each report: Done, and the bundle."""
    root = Path(shutil.copytree(scanned, tmp_path_factory.mktemp("wb-standalone") / "project"))
    out = root / "build" / "bundles"
    found: dict[str, Any] = {"root": root, "out": out}
    for report, name in FILES.items():
        done = harness(root, "workbook", "extract", str(root / FOLDER / name), "--out", str(out))
        path = out / f"{SLUGS[report]}.workbook.yaml"
        found[report] = (done, load(path) if done.code == 0 and path.is_file() else None)
    return found


@pytest.fixture(scope="module")
def extracted(scanned: Path, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Eight migrations scaffolded after the workbook scan, each run through `harness extract`."""
    root = Path(shutil.copytree(scanned, tmp_path_factory.mktemp("wb-extracted") / "project"))
    scaffold(root)
    found: dict[str, Any] = {"root": root}
    for report in FILES:
        found[report] = harness(root, "extract", report)
    return found
