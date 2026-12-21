"""What the `dbt` transform binding renders and how it runs (SPEC 10, 20; problem `transforms`).

dbt runs in a subprocess with HOME pointed at an empty folder, writes its target and logs under
`build/`, sends no usage data, and declares enforced model contracts with the core check's types.
These are dbt specifics, so they live here and not in the binding-neutral conformance suite.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_project import Done, Project, create
from estate_support import ROOT
from ruamel.yaml import YAML

from harness.core.registry import discover_bindings, is_installed

(DBT,) = [info for info in discover_bindings("transform") if info.name == "dbt"]
pytestmark = pytest.mark.skipif(not is_installed(DBT), reason="dbt is not installed")

MART = "tr.mart.retail.monthly_net_revenue"
OUT = Path("build/transform/dbt/duckdb")
# Written by hand from the contracts: DuckDB types through platforms/duckdb/typemap.yaml.
TYPES = {
    "stg_salesdb__sales_order": {
        "order_id": "BIGINT",
        "ordered_at": "TIMESTAMP",
        "order_date": "DATE",
        "region_code": "VARCHAR",
        "customer_id": "BIGINT",
        "gross_amount": "DECIMAL(18,2)",
        "order_status": "VARCHAR",
        "is_deleted": "BOOLEAN",
    },
    "mart_monthly_net_revenue": {
        "report_month": "VARCHAR",
        "region": "VARCHAR",
        "net_revenue": "DECIMAL(38,6)",
        "order_count": "BIGINT",
    },
}
# Hides dbt from the harness process, as if the extra were not installed.
NO_DBT = """
import sys


class _NoDbt:
    def find_spec(self, name, path=None, target=None):
        if name == "dbt" or name.startswith("dbt."):
            raise ModuleNotFoundError(name)
        return None


sys.meta_path.insert(0, _NoDbt())
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Project, Done]]:
    folder = tmp_path_factory.mktemp("transform-dbt")
    project = create(folder / "project")
    shutil.copytree(ROOT / "transforms", folder / "project" / "transforms")
    project.json("ingest", "run", "ing.salesdb.sales_order").ok()
    yield project, project.json("transform", "build", MART, "--binding", "dbt")
    shutil.rmtree(folder, ignore_errors=True)


def project_of(built: tuple[Project, Done]) -> Project:
    project, done = built
    done.ok()
    return project


def files_named(root: Path, name: str) -> list[Path]:
    return sorted(path for path in root.rglob(name) if path.is_file())


def plain(kind: str) -> str:
    return re.sub(r"\s+", "", kind).upper()


def test_dbt_leaves_the_home_folder_empty(built: tuple[Project, Done]) -> None:
    project = project_of(built)
    assert sorted(project.home.rglob("*")) == []


def test_dbt_writes_its_target_and_logs_under_build(built: tuple[Project, Done]) -> None:
    project = project_of(built)
    manifests = files_named(project.root, "manifest.json")
    logs = files_named(project.root, "dbt.log")
    assert manifests, "dbt wrote no target/manifest.json"
    assert logs, "dbt wrote no logs/dbt.log"
    build = project.root / "build"
    assert all(path.is_relative_to(build) for path in manifests + logs), manifests + logs


def test_dbt_sends_no_anonymous_usage_data(built: tuple[Project, Done]) -> None:
    """dbt writes `.user.yml` with a tracking id when usage statistics are on."""
    project = project_of(built)
    assert files_named(project.root, ".user.yml") == []
    assert files_named(project.home, ".user.yml") == []


def test_the_rendered_dbt_project_is_complete(built: tuple[Project, Done]) -> None:
    project = project_of(built)
    out = project.root / OUT
    for name in ("dbt_project.yml", "profiles.yml"):
        assert (out / name).is_file(), f"{OUT / name} is missing"
    models = {path.stem for path in (out / "models").rglob("*.sql")}
    assert set(TYPES) <= models
    assert list((out / "models").rglob("*.yml")), "no model properties"
    profiles = YAML(typ="safe").load((out / "profiles.yml").read_text(encoding="utf-8"))
    targets = [t for p in profiles.values() if isinstance(p, dict) for t in p["outputs"].values()]
    assert targets
    assert {t["type"] for t in targets} == {"duckdb"}
    # Where dbt wrote is proven by the relations in `.local/target.duckdb` (conformance suite).
    # The profile itself must not name a folder of this machine, so that rendering stays pure.
    assert all(str(project.root) not in str(t["path"]) for t in targets)
    assert all(str(Path.home()) not in str(t["path"]) for t in targets)


def test_models_declare_enforced_contracts_with_the_core_types(built: tuple[Project, Done]) -> None:
    """Read from dbt's own manifest, so it is what dbt understood, not what we meant to write."""
    project = project_of(built)
    (manifest,) = files_named(project.root / "build", "manifest.json")
    nodes: dict[str, Any] = json.loads(manifest.read_text(encoding="utf-8"))["nodes"]
    models = {n["name"]: n for n in nodes.values() if n["resource_type"] == "model"}
    for name, types in TYPES.items():
        node = models[name]
        assert node["contract"]["enforced"] is True, name
        declared = {column: plain(c["data_type"] or "") for column, c in node["columns"].items()}
        assert declared == types, name
        assert list(node["columns"]) == list(types), f"{name}: columns out of order"


def test_without_dbt_the_binding_is_not_installed(tmp_path: Path) -> None:
    project = create(tmp_path / "project", estate=False)
    shutil.copytree(ROOT / "transforms", tmp_path / "project" / "transforms")
    hide = tmp_path / "hide"
    hide.mkdir()
    (hide / "sitecustomize.py").write_text(NO_DBT, encoding="utf-8")
    done = project.json("transform", "build", "--binding", "dbt", env={"PYTHONPATH": str(hide)})
    assert done.code == 2, done.text
    assert "uv sync --extra dbt" in done.text
    assert "Traceback" not in done.text
