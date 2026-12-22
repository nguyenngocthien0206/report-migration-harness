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
        # A fixed wide terminal: rich would otherwise cut names in text tables. Typer forces a
        # styled terminal when it sees these variables (GitHub Actions sets the first), and
        # NO_COLOR keeps bold, which splits `--steps` in help text; output must not depend on CI.
        forcing = ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS")
        inherited = {key: value for key, value in os.environ.items() if key not in forcing}
        full_env = {**inherited, "COLUMNS": "240", "NO_COLOR": "1", **(env or {})}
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


@pytest.fixture(scope="session")
def examples() -> Path:
    """The example project of `artifact-validation`. Read only: use `project` to change files."""
    return ROOT / "tests" / "fixtures" / "examples"


@pytest.fixture
def project(tmp_path: Path, examples: Path) -> Path:
    """Copy the example project, so that a test can break an artifact safely."""
    return Path(shutil.copytree(examples, tmp_path / "project"))


@pytest.fixture
def edit(project: Path) -> Callable[[str, str, str], int]:
    """Replace a text that occurs once and return the line of the first changed character."""

    def replace(file: str, old: str, new: str) -> int:
        path = project / file
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {file}"
        path.write_text(text.replace(old, new), encoding="utf-8")
        pairs = enumerate(zip(old, new, strict=False))
        same = next((i for i, (a, b) in pairs if a != b), min(len(old), len(new)))
        changed = text.index(old) + same
        return text.count("\n", 0, changed) + 1

    return replace


@pytest.fixture
def expect_finding(project: Path) -> Callable[..., None]:
    """Lint the whole copied project and assert an error finding in `file`."""

    def expect(file: str, rule: str, *texts: str, line: int | None = None) -> None:
        # Imported here: the other tests must run even when the linter cannot be imported.
        from harness.core.lint import lint

        report = lint(project)
        assert not report.passed, f"expected {rule} in {file}, but lint passed"
        in_file = [f for f in report.findings if f.location.partition(":")[0] == file]
        found = [
            f
            for f in in_file
            if f.rule == rule and all(text in f"{f.message}\n{f.hint}" for text in texts)
        ]
        assert found, f"no {rule} with {texts} in {file}; its findings: {in_file}"
        assert len({(f.location, f.message) for f in found}) == len(found), "reported twice"
        assert all(f.severity == "error" and f.message for f in found)
        if line is not None:
            assert f"{file}:{line}" in [f.location for f in found]

    return expect
