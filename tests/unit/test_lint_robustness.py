"""Agents write these files, so any shape of data gives findings and never a traceback."""

from __future__ import annotations

import copy
import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from harness.core.lint import check_artifact
from harness.core.loading import Document
from harness.core.project import Artifact, Project


@pytest.fixture(scope="module")
def loaded(examples: Path) -> Project:
    return Project.load(examples)


def positions(data: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    """Yield the path of every value. Items of a list look alike, so the first one is enough."""
    items = data.items() if isinstance(data, dict) else enumerate(data[:1])
    for key, value in items:
        yield (*path, key)
        if isinstance(value, dict | list):
            yield from positions(value, (*path, key))


def with_value(data: Any, path: tuple[Any, ...], value: Any) -> Any:
    changed = copy.deepcopy(data)
    target = changed
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    return changed


def test_wrong_type_anywhere_is_never_a_crash(loaded: Project) -> None:
    """Put a list and a mapping at every place of one artifact per kind."""
    first: dict[str, Artifact] = {}
    for artifact in loaded.artifacts.values():
        if artifact.document and artifact.kind != "canonical_sql":
            name = str(artifact.data.get("id", "")).partition(".")[0]
            first.setdefault(f"{artifact.kind}:{name}", artifact)
    assert len(first) > 40
    for artifact in first.values():
        for path in positions(artifact.data):
            for value in (["x"], {"x": ["y"]}):
                data = with_value(artifact.data, path, value)
                broken = dataclasses.replace(artifact, document=Document(data, {}))
                artifacts = {**loaded.artifacts, artifact.path: broken}
                project = dataclasses.replace(loaded, artifacts=artifacts)
                try:
                    check_artifact(project, broken)
                except Exception as error:
                    pytest.fail(f"{artifact.path} {path} = {value!r}: {error!r}")
