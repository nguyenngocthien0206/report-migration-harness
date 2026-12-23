"""`harness metrics render`: what each full semantic binding writes, and that it is deterministic.

SPEC 10: rendered output goes to `build/<layer>/<binding>/<platform>/`; renders are pure and
deterministic. `sql_views` writes one view per metric, parts first, and a manifest.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest
from semantic_metrics import build_synthetic
from semantic_support import (
    GENERATED,
    METRICFLOW,
    SQL_VIEWS,
    example_copy,
    full_bindings,
    harness,
    tree,
)

NET = "retail-ecommerce/net_revenue"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = example_copy(tmp_path / "project")
    build_synthetic(project)
    return project


def rendered(root: Path, ref: str, binding: str, *extra: str) -> dict[str, object]:
    done = harness(root, "metrics", "render", ref, "--binding", binding, *extra)
    assert done.code == 0, done.text
    return done.data


@pytest.mark.parametrize("binding", full_bindings())
def test_render_writes_to_the_default_folder_and_reports_its_files(
    root: Path, binding: str
) -> None:
    data = rendered(root, NET, binding)
    out = root / "build" / "semantic" / binding / "duckdb" / "retail-ecommerce__net_revenue"
    assert Path(str(data["out"])).resolve() == out.resolve()
    assert data["metric"] == f"{NET}@1"
    assert data["binding"] == binding
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert data["files"] == files
    assert files


@pytest.mark.parametrize("binding", full_bindings())
@pytest.mark.parametrize(
    "ref", [NET, "retail-ecommerce/pending_share", "retail-ecommerce/gross_3d"]
)
def test_render_is_deterministic(root: Path, tmp_path: Path, binding: str, ref: str) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    rendered(root, ref, binding, "--out", str(first))
    rendered(root, ref, binding, "--out", str(second))
    assert tree(first) == tree(second)
    assert tree(first)


@pytest.mark.parametrize("binding", full_bindings())
def test_render_replaces_what_was_in_the_folder(root: Path, tmp_path: Path, binding: str) -> None:
    out = tmp_path / "out"
    rendered(root, "retail-ecommerce/pending_share", binding, "--out", str(out))
    stale = out / "stale.sql"
    stale.write_text("select 1;\n", encoding="utf-8")
    rendered(root, NET, binding, "--out", str(out))
    assert not stale.exists()


@pytest.mark.parametrize("binding", full_bindings())
def test_full_bindings_never_report_unsupported_constructs(root: Path, binding: str) -> None:
    for ref in (NET, "retail-ecommerce/settled_amount", "retail-ecommerce/gross_3d"):
        assert rendered(root, ref, binding)["unsupported"] == []


# --- sql_views ------------------------------------------------------------------------------------


def test_sql_views_writes_one_view_per_metric_parts_first_and_a_manifest(
    root: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    data = rendered(root, "retail-ecommerce/pending_share", SQL_VIEWS, "--out", str(out))
    assert data["files"] == sorted(
        ["gross_amount.sql", "manifest.json", "pending_amount.sql", "pending_share.sql"]
    )
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    views = manifest["views"]
    assert views[-1] == "pending_share.sql"
    assert sorted(views[:-1]) == ["gross_amount.sql", "pending_amount.sql"]
    for name in views:
        text = (out / name).read_text(encoding="utf-8")
        assert text.splitlines()[0] == GENERATED
        assert f"create or replace view metrics.{name.removesuffix('.sql')} as" in text.lower()


def test_sql_views_scripts_run_on_duckdb_in_manifest_order(root: Path, tmp_path: Path) -> None:
    """The rendered views are plain DuckDB SQL over a table named after the entity."""
    out = tmp_path / "out"
    rendered(root, "retail-ecommerce/settled_amount", SQL_VIEWS, "--out", str(out))
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    with duckdb.connect() as connection:
        connection.execute(
            "create table orders (order_id bigint, order_date date, region varchar,"
            " gross_amount_incl_tax decimal(38,6), tax_rate decimal(38,6), status varchar,"
            " is_deleted boolean, ordered_at timestamp)"
        )
        connection.execute(
            "insert into orders values (1, '2026-02-01', 'HN', 100, 0.1, 'fulfilled', false, null),"
            " (2, '2026-02-01', 'HN', 30, 0.1, 'pending', false, null)"
        )
        connection.execute("create schema metrics")
        for name in manifest["views"]:
            connection.execute((out / name).read_text(encoding="utf-8"))
        found = connection.execute("select * from metrics.settled_amount").fetchall()
    assert [(str(day), float(value)) for day, value in found] == [("2026-02-01", 100.0)]


def test_metricflow_and_sql_views_render_into_separate_folders(root: Path) -> None:
    first = rendered(root, NET, SQL_VIEWS)["out"]
    second = rendered(root, NET, METRICFLOW)["out"]
    assert first != second
    assert Path(str(first)).is_dir()
    assert Path(str(second)).is_dir()


def test_render_of_an_unknown_metric_exits_2(root: Path) -> None:
    done = harness(root, "metrics", "render", "retail-ecommerce/nope", "--binding", SQL_VIEWS)
    assert done.code == 2, done.text
    assert "retail-ecommerce/nope" in done.data["error"]["message"]


@pytest.mark.parametrize("binding", full_bindings())
def test_render_never_clears_a_folder_that_holds_something_else(
    root: Path, tmp_path: Path, binding: str
) -> None:
    """`--out` is cleared only when it holds a render of the same binding (spec-guardian)."""
    out = tmp_path / "mine"
    out.mkdir()
    keep = out / "notes.txt"
    keep.write_text("not a render\n", encoding="utf-8")
    done = harness(root, "metrics", "render", NET, "--binding", binding, "--out", str(out))
    assert done.code == 2, done.text
    assert keep.read_text(encoding="utf-8") == "not a render\n"


def test_render_refuses_a_file_as_out(root: Path, tmp_path: Path) -> None:
    out = tmp_path / "file.txt"
    out.write_text("x\n", encoding="utf-8")
    done = harness(root, "metrics", "render", NET, "--binding", SQL_VIEWS, "--out", str(out))
    assert done.code == 2, done.text
    assert out.read_text(encoding="utf-8") == "x\n"


def test_metricflow_render_lets_metricflow_filter_and_aggregate(root: Path) -> None:
    """Native design (owner, 2026-12-23; Q-089): a semantic model per entity over the entity as it
    is, every column a dimension, the measure an aggregation, filters as `Dimension()` filters."""
    from semantic_support import read_yaml

    out = Path(str(rendered(root, NET, METRICFLOW)["out"]))
    entity = (out / "models" / "hsm_entity_orders.sql").read_text(encoding="utf-8")
    assert "select * from orders" in entity
    assert "where" not in entity.lower()
    semantic = read_yaml(out / "models" / "semantic.yml")
    models = {model["name"]: model for model in semantic["semantic_models"]}
    assert list(models) == ["orders"]
    assert models["orders"]["model"] == "ref('hsm_entity_orders')"
    dimensions = {item["name"] for item in models["orders"]["dimensions"]}
    assert {"order_id", "order_date", "region", "status", "is_deleted"} <= dimensions
    assert all(measure["agg"] == "sum" for measure in models["orders"]["measures"])
    filtered = [metric for metric in semantic["metrics"] if metric.get("filter")]
    assert filtered, semantic["metrics"]
    for metric in filtered:
        assert all("Dimension('orders__" in text for text in metric["filter"]), metric
