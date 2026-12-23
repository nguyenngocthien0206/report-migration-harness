"""Rendering a pattern gives the same bytes every time and never holds the time of a run.

A history takes its time from the run, so a renderer that wrote it into a file would make two runs
of the same job differ, and a clock function would make two bindings differ (SPEC 10, Q-097).
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from harness.core.config import load_config
from harness.core.project import Project
from harness.core.registry import discover_bindings, is_installed, load
from harness.core.transform.job import compile_job

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance" / "transform"))

from pattern_fixtures import PATTERN_TRANSFORMS, every_pattern_file

ROOT = Path(__file__).resolve().parents[2]
FULL = [info for info in discover_bindings("transform") if info.target_status == "full"]
PARAMS = [
    pytest.param(
        info.name,
        marks=pytest.mark.skipif(not is_installed(info), reason=f"{info.name} is not installed"),
    )
    for info in FULL
]
CLOCK = re.compile(r"\b(now|get_current_timestamp|today)\s*\(|\bcurrent_(date|timestamp)\b", re.I)


@pytest.fixture(scope="module")
def pattern_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("pattern-render") / "project"
    for name in ("catalog", "governance", "packs", "platforms", "standards", "transforms"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copy(ROOT / "harness.yaml", root / "harness.yaml")
    for name, text in every_pattern_file().items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def render(root: Path, binding: str, out: Path) -> dict[str, bytes]:
    """Compile every pattern anew and render them as one project."""
    project, config = Project.load(root), load_config(root, {})
    jobs: list[Any] = [
        compile_job(project, config, name, binding=binding).model_dump(mode="json")
        for name in PATTERN_TRANSFORMS
    ]
    tool = load("transform", binding)()
    tool.render({"jobs": jobs}, {"name": "duckdb"}, out)
    assert tool.validate(out) == []
    return {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    }


@pytest.mark.parametrize("binding", PARAMS)
def test_every_pattern_renders_to_the_same_bytes(
    pattern_root: Path, tmp_path: Path, binding: str
) -> None:
    first = render(pattern_root, binding, tmp_path / "first")
    assert first == render(pattern_root, binding, tmp_path / "a_folder_with_another_name")
    for name in PATTERN_TRANSFORMS:
        assert any(name.rsplit(".", 1)[1] in path for path in first), name


@pytest.mark.parametrize("binding", PARAMS)
def test_no_rendered_file_reads_a_clock(pattern_root: Path, tmp_path: Path, binding: str) -> None:
    for name, content in render(pattern_root, binding, tmp_path / "out").items():
        text = content.decode("utf-8")
        assert CLOCK.search(text) is None, f"{name}: {CLOCK.search(text)}"
        assert str(tmp_path) not in text and str(pattern_root) not in text, name
