"""Physical design never changes results (SPEC 31): builds with and without `physical` are equal.

DuckDB supports only `table_format: native`, so the optional partitioning and clustering of the test
transforms are ignored with a warning, and a non-optional one stops plan and build. Neither DuckDB
binding reads the block yet, so equal rows are expected here; the proof that rendering the block
keeps the rows comes with `platform-rendering`.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from estate_project import Done, Project, Results, parallel
from transform_fixtures import (
    EVERY_TRANSFORM,
    OVERWRITE,
)
from transform_support import (
    Snapshot,
    build,
    edit_transform,
    failed,
    full_bindings,
    read,
    relation,
    snapshot,
    transform_file,
    without_physical,
    workspace,
)

from harness.core.registry import discover_bindings, is_installed

BINDINGS = full_bindings()
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in BINDINGS
]


@dataclass(frozen=True, slots=True)
class Built:
    project: Project
    done: Done
    rows: Snapshot


@pytest.fixture(scope="module")
def pristine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    yield from workspace(tmp_path_factory, "transform-physical")


@pytest.fixture(scope="module")
def runs(pristine: Project) -> Results[tuple[str, str], Built]:
    def run(binding: str, variant: str) -> Built:
        project = pristine.copy(pristine.root.with_name(f"{variant}-{binding}"))
        if variant == "without":
            without_physical(project)
        elif variant == "required":
            edit_transform(project, OVERWRITE, lambda data: data["physical"].pop("optional"))
        done = build(project, binding=binding)
        return Built(project, done, snapshot(project, binding))

    variants = ("with", "without", "required")
    return parallel(
        {(b, v): (lambda b=b, v=v: run(b, v)) for b in BINDINGS if INSTALLED[b] for v in variants}
    )


def test_the_test_project_asks_for_physical_design(pristine: Project) -> None:
    physical = pristine.read(transform_file(pristine, OVERWRITE))["physical"]
    assert physical["optional"] is True
    assert physical["partition_by"] and physical["cluster_by"]


@pytest.mark.parametrize("name", EVERY_TRANSFORM)
@pytest.mark.parametrize("binding", PARAMS)
def test_output_is_identical_with_and_without_the_physical_block(
    runs: Results[tuple[str, str], Built], binding: str, name: str
) -> None:
    with_block, without_block = runs[binding, "with"], runs[binding, "without"]
    with_block.done.ok()
    without_block.done.ok()
    left, right = with_block.rows[name], without_block.rows[name]
    assert left is not None
    assert right is not None
    assert left.columns == right.columns
    assert left.hashes() == right.hashes()


@pytest.mark.parametrize("binding", PARAMS)
def test_optional_unsupported_physical_items_are_ignored_with_a_warning(
    runs: Results[tuple[str, str], Built], binding: str
) -> None:
    def warnings(built: Built) -> str:
        (item,) = [i for i in built.done.ok()["transforms"] if i["id"] == OVERWRITE]
        return " ".join(item["warnings"]).lower()

    assert "partition_by" in warnings(runs[binding, "with"])
    assert "cluster_by" in warnings(runs[binding, "with"])
    assert "partition_by" not in warnings(runs[binding, "without"])


@pytest.mark.parametrize("binding", PARAMS)
def test_a_required_unsupported_physical_item_stops_the_build(
    runs: Results[tuple[str, str], Built], binding: str
) -> None:
    built = runs[binding, "required"]
    failed(built.done, 2, "partition_by")
    assert read(built.project, relation(built.project, OVERWRITE, binding)) is None
