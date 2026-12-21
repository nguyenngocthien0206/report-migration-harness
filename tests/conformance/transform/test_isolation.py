"""Every transform binding stays inside the project: files under `build/`, data in `.local/`.

Nothing may land in the home folder (a tool's settings or usage cookie, SPEC 20), nor next to the
specs. `harness` runs with HOME pointed at an empty folder of its own (`Project.run`).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from estate_project import Done, Project, Results, parallel
from transform_fixtures import (
    MART,
)
from transform_support import (
    build,
    full_bindings,
    workspace,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]
ALLOWED_NEW = {"build", ".harness"}  # rendered files, and the audit trail of harness.yaml
# Names that tools leave behind: dbt's target, logs and usage cookie, and its project files.
TOOL_LEFTOVERS = {"target", "logs", "dbt_packages", ".user.yml", "profiles.yml", "dbt_project.yml"}


@dataclass(frozen=True, slots=True)
class Run:
    project: Project
    top_before: set[str]
    files_before: set[str]
    paths_before: set[str]
    done: Done


def paths_outside_build(root: Path) -> set[str]:
    """Every file and folder of a project, except rendered files, in local data too."""
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.relative_to(root).parts[0] != "build"
    }


def files_outside_build(root: Path) -> set[str]:
    """Every file of a project, except rendered files and local data."""
    return {
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).parts[0] not in {"build", ".local", ".harness"}
    }


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "transform-isolation", extras=False)


@pytest.fixture(scope="module")
def runs(pristine: Project) -> Results[str, Run]:
    def run(binding: str) -> Run:
        project = pristine.copy(pristine.root.with_name(f"isolated-{binding}"))
        assert not project.home.exists(), "a copy starts with a home folder of its own"
        top = {path.name for path in project.root.iterdir()}
        files = files_outside_build(project.root)
        paths = paths_outside_build(project.root)
        return Run(project, top, files, paths, build(project, MART, binding=binding))

    return parallel({b: (lambda b=b: run(b)) for b in BINDINGS if INSTALLED[b]})


@pytest.mark.parametrize("binding", PARAMS)
def test_the_home_folder_stays_empty(runs: Results[str, Run], binding: str) -> None:
    run = runs[binding]
    run.done.ok()
    left = sorted(p.relative_to(run.project.home).as_posix() for p in run.project.home.rglob("*"))
    assert left == []


@pytest.mark.parametrize("binding", PARAMS)
def test_rendered_files_go_to_build_and_nothing_else_changes(
    runs: Results[str, Run], binding: str
) -> None:
    run = runs[binding]
    run.done.ok()
    folder = run.project.root / "build" / "transform" / binding / "duckdb"
    assert folder.is_dir() and any(folder.iterdir()), f"nothing rendered in {folder}"
    top = {path.name for path in run.project.root.iterdir()}
    assert sorted(top - run.top_before - ALLOWED_NEW) == []
    assert files_outside_build(run.project.root) == run.files_before


@pytest.mark.parametrize("binding", PARAMS)
def test_tool_leftovers_stay_under_build(runs: Results[str, Run], binding: str) -> None:
    run = runs[binding]
    run.done.ok()
    new = paths_outside_build(run.project.root) - run.paths_before
    assert sorted(path for path in new if Path(path).name in TOOL_LEFTOVERS) == []
