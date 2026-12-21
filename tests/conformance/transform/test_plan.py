"""`harness plan <transform id>`: which transform binding a platform gets, and why (SPEC 10, 31).

No data is needed: planning reads specs, contracts, `harness.yaml` and the platform profiles.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, create
from estate_support import ROOT
from transform_fixtures import (
    MART,
    MERGE,
    OVERWRITE,
    SCD2,
    STAGING,
    add_scd2,
    extra_files,
    write_files,
)
from transform_support import (
    edit_transform,
    first_choice,
    full_bindings,
)

BINDINGS = full_bindings()


@pytest.fixture(scope="module")
def planned(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Project]:
    folder = tmp_path_factory.mktemp("transform-plan")
    project = create(folder / "project", estate=False)
    shutil.copytree(ROOT / "transforms", folder / "project" / "transforms")
    write_files(project, extra_files())
    yield project
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def changed(planned: Project, tmp_path: Path) -> Project:
    """A copy to break."""
    return planned.copy(tmp_path / "project")


def plan(project: Project, name: str) -> Done:
    return project.json("plan", name, "--platform", "duckdb")


def only_platform(done: Done) -> dict[str, Any]:
    (found,) = done.data["platforms"]
    assert found["platform"] == "duckdb"
    return found


def physical(done: Done) -> dict[str, dict[str, Any]]:
    """Physical items by kind. An item may name its detail: `partition_by.order_date:month`."""
    found: dict[str, dict[str, Any]] = {}
    for item in only_platform(done)["physical"]:
        kind = item["item"].split(".", 1)[0]
        assert kind not in found, f"{kind} planned twice"
        found[kind] = item
    return found


@pytest.mark.parametrize("name", [STAGING, MART, MERGE])
def test_every_full_binding_can_build_the_demo_transforms(planned: Project, name: str) -> None:
    done = plan(planned, name)
    data = done.ok()
    assert (data["transform"], data["passed"]) == (name, True)
    chosen = only_platform(done)
    assert chosen["binding"] == first_choice()
    considered = {item["binding"]: item for item in chosen["considered"]}
    for binding in BINDINGS:
        assert binding in considered, f"{binding} was not considered"
        assert considered[binding]["usable"] is True, considered[binding]["reasons"]


def test_optional_physical_items_that_duckdb_lacks_are_warnings(planned: Project) -> None:
    done = plan(planned, OVERWRITE)
    assert done.ok()["passed"] is True
    items = physical(done)
    assert items["table_format"]["supported"] is True
    for item in ("partition_by", "cluster_by"):
        assert (items[item]["supported"], items[item]["optional"]) == (False, True), items[item]
    assert any("partition_by" in text for text in only_platform(done)["warnings"])


def test_a_required_physical_item_that_duckdb_lacks_fails_the_plan(changed: Project) -> None:
    edit_transform(changed, OVERWRITE, lambda data: data["physical"].pop("optional"))
    done = plan(changed, OVERWRITE)
    assert done.code == 1, done.text
    assert done.data["passed"] is False
    item = physical(done)["partition_by"]
    assert (item["supported"], item["optional"]) == (False, False)
    assert item["detail"]


def test_a_transform_without_physical_design_plans_no_physical_item(planned: Project) -> None:
    assert physical(plan(planned, MERGE)) == {}


def test_patterns_of_modeling_patterns_are_refused_by_every_binding(changed: Project) -> None:
    add_scd2(changed)
    done = plan(changed, SCD2)
    assert done.code == 1, done.text
    assert done.data["passed"] is False
    chosen = only_platform(done)
    assert chosen["binding"] is None
    considered = {item["binding"]: item for item in chosen["considered"]}
    for binding in BINDINGS:
        assert considered[binding]["usable"] is False
        assert any("modeling-patterns" in reason for reason in considered[binding]["reasons"])


def test_an_unknown_transform_is_a_usage_error(planned: Project) -> None:
    done = plan(planned, "tr.mart.sales.nothing_here")
    assert done.code == 2, done.text
    assert "Traceback" not in done.text


def test_ingestion_specs_are_still_planned(planned: Project) -> None:
    done = plan(planned, "ing.salesdb.sales_order")
    assert done.code == 0, done.text
    assert "transform" not in done.data
