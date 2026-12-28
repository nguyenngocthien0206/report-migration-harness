"""Solved when: "the scripted hook test blocks editing an approved oracle outside build mode".

The real hook script with the real `harness guard --hook`, on this repository: an agent that works
on one of the 8 demo migrations cannot edit what the owner approved, and can write its mart. The
hook only answers; nothing is edited here. The mode comes from the environment, which wins over the
settings file of this machine.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from git_repo import clean_env
from harness.core.oracle import find_migration
from harness.core.project import Artifact, Project, files_of

ROOT = Path(__file__).resolve().parents[2]
IDS = ("MKT-001", "MKT-002", "RET-001", "RET-002", "RET-003", "TEL-001", "TEL-002", "TEL-003")
FIGURES = "reconciliations/control_figures/"
RUNTIME, BUILD = {"HARNESS_MODE": "runtime"}, {"HARNESS_MODE": "build"}


@cache
def project() -> Project:
    """This repository, read only."""
    return Project.load(ROOT)


def contract(name: str) -> Artifact:
    (found,) = project().named("contract", name)
    return found


def control_figures(manifest: Artifact) -> list[str]:
    """The figure files that the L4 recons of a migration compare."""
    found = []
    for name in manifest.data["reconciliations"]:
        if name.startswith("rec.l4."):
            (recon,) = project().named("recon", name)
            refs = [str((recon.data.get(side) or {}).get("ref")) for side in ("left", "right")]
            found += [ref for ref in refs if ref.startswith(FIGURES)]
    return found


def metric_fixtures(manifest: Artifact) -> list[str]:
    """One fixture of every pack metric that a mart of the migration names."""
    specs = [project().artifacts[path].data for path in manifest.data["transforms"]]
    refs = [
        str(item["value"])
        for spec in specs
        if spec["layer"] == "mart"
        for column in contract(spec["output"]["contract"]).data["schema"][0]["properties"]
        for item in column.get("customProperties") or []
        if item["property"] == "harness.metricRef"
    ]
    found = []
    for ref in sorted(set(refs)):
        pack, _, name = ref.partition("@")[0].partition("/")
        folder = ROOT / "packs" / pack / "metrics" / "fixtures" / name
        found.append(sorted(folder.glob("*.yaml"))[0].relative_to(ROOT).as_posix())
    return found


@dataclass(frozen=True)
class Files:
    """What a migration protects, by what it is, and what its agent may write."""

    oracles: dict[str, list[str]]
    marts: list[str]


@cache
def files(migration: str) -> Files:
    manifest = find_migration(project(), migration)
    legacy = manifest.data["legacy"]
    bundle = project().artifacts[f"{manifest.folder}/{legacy['bundle']}"]
    reference = sorted((ROOT / "evals" / "reference" / migration).rglob("mart_*.sql"))
    specs = [project().artifacts[path] for path in manifest.data["transforms"]]
    return Files(
        {
            "legacy bundle": [bundle.path],
            "legacy definition": [f"{manifest.folder}/{bundle.data['object']['definition_file']}"],
            "legacy contract": [contract(legacy["contract"]).path],
            "target contract": [contract(manifest.data["target"]["contract"]).path],
            "metric fixture": metric_fixtures(manifest),
            "reference answer": [path.relative_to(ROOT).as_posix() for path in reference],
            "control figure": control_figures(manifest),
        },
        [
            path
            for spec in specs
            if spec.data["layer"] == "mart"
            for path in [spec.path, *files_of(spec.data, "sql", spec.folder)]
        ],
    )


@pytest.fixture(scope="module")
def programs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """The only programs the hook finds. `uv run --quiet harness ARGS` runs this environment."""
    folder = tmp_path_factory.mktemp("bin")
    for name in ("bash", "sh", "git", "python3"):
        found = shutil.which(name)
        assert found, f"{name} is needed by the hook"
        (folder / name).symlink_to(os.path.realpath(found))
    script = Path(sys.executable).parent / "harness"
    (folder / "uv").write_text(f'#!/bin/sh\nshift 3\nexec "{script}" "$@"\n', encoding="utf-8")
    (folder / "uv").chmod(0o755)
    yield folder


def ask(programs: Path, path: str, mode: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """What Claude Code does before an edit."""
    call: dict[str, Any] = {"tool_name": "Edit", "tool_input": {"file_path": str(ROOT / path)}}
    env = {**clean_env(), "PATH": str(programs), "CLAUDE_PROJECT_DIR": str(ROOT), **mode}
    return subprocess.run(
        [str(programs / "bash"), str(ROOT / ".claude" / "hooks" / "protect-paths.sh")],
        input=json.dumps(call),
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def answers(programs: Path, paths: list[str], mode: dict[str, str]) -> dict[str, int]:
    """The exit code per path, asked side by side. A blocked path is named to the agent."""
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda path: ask(programs, path, mode), paths))
    for path, result in zip(paths, results, strict=True):
        assert result.returncode in {0, 2}, (path, result.stderr)
        assert result.returncode == 0 or path in result.stderr, result.stderr
    return {path: result.returncode for path, result in zip(paths, results, strict=True)}


def test_every_migration_has_every_kind_of_oracle() -> None:
    """Otherwise the tests below would pass on an empty list."""
    known = {str(item.data["id"]) for item in project().by_id("manifest").values()}
    assert known == set(IDS)
    for migration in IDS:
        found = files(migration)
        assert {kind for kind, paths in found.oracles.items() if not paths} == set(), migration
        assert found.marts, migration
        for path in [*found.marts, *(p for paths in found.oracles.values() for p in paths)]:
            assert (ROOT / path).is_file(), path


@pytest.mark.parametrize("migration", IDS)
def test_an_approved_oracle_is_blocked_outside_build_mode(programs: Path, migration: str) -> None:
    oracles = files(migration).oracles
    found = answers(programs, [path for paths in oracles.values() for path in paths], RUNTIME)
    allowed = {kind: [p for p in paths if found[p] == 0] for kind, paths in oracles.items()}
    assert {kind: paths for kind, paths in allowed.items() if paths} == {}


@pytest.mark.parametrize("migration", IDS)
def test_the_mart_of_a_migration_is_allowed(programs: Path, migration: str) -> None:
    """The agent's own work, from `implemented` on as well: the review of the pull request is the
    control there (Appendix C). A hook that blocks everything would pass the test above."""
    marts = files(migration).marts
    assert answers(programs, marts, RUNTIME) == dict.fromkeys(marts, 0)


def test_only_build_mode_opens_an_oracle(programs: Path) -> None:
    """The same file, so the block above comes from the mode and the approval."""
    (path,) = files("RET-001").oracles["target contract"]
    assert answers(programs, [path], BUILD) == {path: 0}
    assert answers(programs, [path], {"HARNESS_MODE": ""}) == {path: 2}
