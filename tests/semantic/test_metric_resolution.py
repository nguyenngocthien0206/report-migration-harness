"""`harness.core.semantic.metrics`: finding a metric by reference, with its parts (SPEC 15.2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from semantic_metrics import build_synthetic, synthetic_ref
from semantic_support import PACK, add_metric, example_copy, fixture, metric, order

from harness.core.project import Project
from harness.core.semantic.metrics import parse_ref, resolve, resolve_all
from harness.errors import ConfigError

NET = "retail-ecommerce/net_revenue"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return example_copy(tmp_path / "project")


def one_fixture() -> dict[str, dict[str, Any]]:
    return {"basic": fixture("One order.", [order(1, "2026-02-01")], [])}


# --- parse_ref ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("core/x", ("core", "x", None)),
        ("retail-ecommerce/net_revenue@1", ("retail-ecommerce", "net_revenue", "1")),
    ],
)
def test_parse_ref_splits_pack_id_and_major(text: str, expected: tuple[str, ...]) -> None:
    assert parse_ref(text) == expected


@pytest.mark.parametrize("text", ["", "net_revenue", "core/", "/net_revenue", "@1", "core"])
def test_parse_ref_refuses_what_is_no_reference(text: str) -> None:
    with pytest.raises(ConfigError) as caught:
        parse_ref(text)
    assert "<pack>/<id>" in str(caught.value)


# --- resolve --------------------------------------------------------------------------------------


def test_resolve_reads_the_metric_its_entity_and_its_fixtures(root: Path) -> None:
    found = resolve(Project.load(root), f"{NET}@1")
    assert found.ref == f"{NET}@1"
    assert found.time_dimension == "order_date"
    assert found.entity is not None
    assert found.entity.columns["order_date"] == "date"
    assert found.entity.columns["gross_amount_incl_tax"] == "number"
    assert [item.case for item in found.fixtures] == [
        "basic",
        "pending_and_cancelled",
        "rounding_after_sum",
    ]


def test_an_unknown_metric_lists_the_known_ones(root: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), "retail-ecommerce/nope")
    message = str(caught.value)
    assert "retail-ecommerce/nope" in message
    assert "retail-ecommerce/net_revenue" in message
    assert "retail-ecommerce/orders_count" in message


def test_a_metric_of_an_unknown_pack_is_unknown(root: Path) -> None:
    with pytest.raises(ConfigError):
        resolve(Project.load(root), "nopack/net_revenue")


def test_another_major_version_is_refused(root: Path) -> None:
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), f"{NET}@2")
    assert "1.0.0" in str(caught.value)
    assert "@2" in str(caught.value)


def test_resolve_all_returns_every_metric_sorted_by_reference(root: Path) -> None:
    refs = [item.ref for item in resolve_all(Project.load(root))]
    assert refs == ["retail-ecommerce/net_revenue@1", "retail-ecommerce/orders_count@1"]


def test_ratio_and_derived_metrics_resolve_their_parts(tmp_path: Path) -> None:
    root = example_copy(tmp_path / "project")
    build_synthetic(root)
    project = Project.load(root)
    ratio = resolve(project, synthetic_ref("pending_share"))
    assert list(ratio.parts) == ["pending_amount", "gross_amount"]
    assert ratio.time_dimension == "order_date"
    assert set(ratio.entities()) == {"orders"}
    derived = resolve(project, synthetic_ref("settled_amount"))
    assert sorted(derived.parts) == ["gross_amount", "pending_amount"]


def test_derived_metrics_that_refer_to_each_other_are_refused(root: Path) -> None:
    add_metric(root, metric("ping", "derived", expression="pong * 2"), one_fixture())
    add_metric(root, metric("pong", "derived", expression="ping + 1"), one_fixture())
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), "retail-ecommerce/ping")
    assert "ping" in str(caught.value)
    assert "pong" in str(caught.value)


def test_a_derived_expression_naming_no_sibling_metric_is_refused(root: Path) -> None:
    add_metric(root, metric("orphan", "derived", expression="nothing_here * 2"), {})
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), "retail-ecommerce/orphan")
    assert "orphan" in str(caught.value)
    assert "net_revenue" in str(caught.value), "the error lists the metrics that exist"


def test_an_entity_without_a_reference_contract_is_refused(root: Path) -> None:
    measure = {"agg": "count", "expr": "return_id"}
    definition = metric("returns_count", "simple", entity="returns", measure=measure)
    add_metric(root, definition, {})
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), "retail-ecommerce/returns_count")
    assert "returns" in str(caught.value)
    assert "reference-contracts/returns.odcs.yaml" in str(caught.value)


def test_a_fixture_file_that_is_missing_is_refused(root: Path) -> None:
    path = root / PACK / "metrics" / "fixtures" / "orders_count" / "no_orders.yaml"
    path.unlink()
    with pytest.raises(ConfigError) as caught:
        resolve(Project.load(root), "retail-ecommerce/orders_count")
    assert "no_orders.yaml" in str(caught.value)
