"""Dependency order of transforms (SPEC 5.6, 5.7): upstream first, cycles refused.

The modules are imported inside the tests, so that the rest of the suite collects before they exist.
"""

from __future__ import annotations

import importlib
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from harness.core.project import Project
from harness.errors import ConfigError

ROOT = Path(__file__).resolve().parents[2]
STAGING = "tr.staging.sales.stg_salesdb__sales_order"
MART = "tr.mart.retail.monthly_net_revenue"
OWNER = "retail-owner@example.com"
FOLDERS = ("catalog", "platforms", "standards", "packs", "ingestion", "transforms", "governance")


def build_order() -> Callable[..., list[str]]:
    found: Callable[..., list[str]] = importlib.import_module(
        "harness.core.transform.graph"
    ).build_order
    return found


def spec(transform_id: str, inputs: dict[str, str], **more: Any) -> dict[str, Any]:
    layer = transform_id.split(".")[1]
    return {
        "id": transform_id,
        "layer": layer,
        "description": "Synthetic transform of a unit test.",
        "output": {"name": transform_id.rsplit(".", 1)[1]},
        "inputs": inputs,
        "sql": f"{transform_id.rsplit('.', 1)[1]}.sql",
        "materialization": "table",
        "grain": ["order_id"],
        "owner": OWNER,
        **more,
    }


def write(root: Path, data: dict[str, Any]) -> None:
    name = data["id"].rsplit(".", 1)[1]
    folder = root / "transforms" / data["layer"] / "sales"
    folder.mkdir(parents=True, exist_ok=True)
    yaml = YAML()
    with (folder / f"{name}.transform.yaml").open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)
    alias = next(iter(data["inputs"]))
    (folder / f"{name}.sql").write_text(f"select order_id from {alias}\n", encoding="utf-8")  # noqa: S608


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A copy of the project with a small chain of synthetic transforms besides RET-001.

    a <- landing; b <- a by id; c <- b by id and a by id; d <- STAGING through its contract.
    """
    for name in FOLDERS:
        shutil.copytree(ROOT / name, tmp_path / name)
    shutil.copy(ROOT / "harness.yaml", tmp_path / "harness.yaml")
    write(tmp_path, spec("tr.staging.sales.chain_a", {"orders": "land.sales.sales_order"}))
    write(tmp_path, spec("tr.intermediate.sales.chain_b", {"a": "tr.staging.sales.chain_a"}))
    write(
        tmp_path,
        spec(
            "tr.intermediate.sales.chain_c",
            {"b": "tr.intermediate.sales.chain_b", "a": "tr.staging.sales.chain_a"},
        ),
    )
    write(tmp_path, spec("tr.intermediate.sales.chain_d", {"orders": "in.sales.orders"}))
    return tmp_path


def test_a_transform_comes_after_the_transform_it_reads() -> None:
    assert build_order()(Project.load(ROOT), [MART]) == [STAGING, MART]


def test_a_contract_input_depends_on_the_transform_that_builds_the_contract(root: Path) -> None:
    order = build_order()(Project.load(root), ["tr.intermediate.sales.chain_d"])
    assert order == [STAGING, "tr.intermediate.sales.chain_d"]


def test_a_landing_input_adds_nothing(root: Path) -> None:
    assert build_order()(Project.load(root), ["tr.staging.sales.chain_a"]) == [
        "tr.staging.sales.chain_a"
    ]


def test_every_upstream_transform_comes_once_and_first(root: Path) -> None:
    order = build_order()(Project.load(root), ["tr.intermediate.sales.chain_c", MART])
    expected = {"tr.staging.sales.chain_a", "tr.intermediate.sales.chain_b", STAGING, MART}
    assert sorted(order) == sorted({*expected, "tr.intermediate.sales.chain_c"})
    assert len(order) == len(set(order))
    a, b, c = (
        order.index(f"tr.{n}")
        for n in (
            "staging.sales.chain_a",
            "intermediate.sales.chain_b",
            "intermediate.sales.chain_c",
        )
    )
    assert a < b < c
    assert order.index(STAGING) < order.index(MART)


def test_the_order_is_the_same_every_time(root: Path) -> None:
    project = Project.load(root)
    names = ["tr.intermediate.sales.chain_c", "tr.intermediate.sales.chain_d", MART]
    assert build_order()(project, names) == build_order()(Project.load(root), names)


def test_a_cycle_is_refused_with_its_transforms(root: Path) -> None:
    write(root, spec("tr.intermediate.sales.cycle_a", {"b": "tr.intermediate.sales.cycle_b"}))
    write(root, spec("tr.intermediate.sales.cycle_b", {"a": "tr.intermediate.sales.cycle_a"}))
    with pytest.raises(ConfigError) as caught:
        build_order()(Project.load(root), ["tr.intermediate.sales.cycle_a"])
    assert "tr.intermediate.sales.cycle_a" in str(caught.value)
    assert "tr.intermediate.sales.cycle_b" in str(caught.value)


def test_a_longer_cycle_is_refused(root: Path) -> None:
    """chain_a reads chain_c, which reads chain_b, which reads chain_a."""
    yaml = YAML()
    folder = root / "transforms"
    path = folder / "staging" / "sales" / "chain_a.transform.yaml"
    data = yaml.load(path.read_text(encoding="utf-8"))
    data["inputs"] = {"orders": "tr.intermediate.sales.chain_c"}
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)
    with pytest.raises(ConfigError) as caught:
        build_order()(Project.load(root), ["tr.intermediate.sales.chain_c"])
    assert "chain_a" in str(caught.value)


def test_an_unknown_transform_is_refused() -> None:
    with pytest.raises(ConfigError, match=r"tr\.mart\.sales\.nothing_here"):
        build_order()(Project.load(ROOT), ["tr.mart.sales.nothing_here"])


def test_levels_group_transforms_that_read_only_earlier_levels(root: Path) -> None:
    """A binding builds one level per run; nothing may read a transform of its own level."""
    graph = importlib.import_module("harness.core.transform.graph")
    project = Project.load(root)
    names = ["tr.intermediate.sales.chain_c", "tr.intermediate.sales.chain_d", MART]
    order = graph.build_order(project, names)
    assert graph.levels(project, order) == [
        ["tr.staging.sales.chain_a", STAGING],
        ["tr.intermediate.sales.chain_b", "tr.intermediate.sales.chain_d", MART],
        ["tr.intermediate.sales.chain_c"],
    ]
    assert graph.levels(project, []) == []
