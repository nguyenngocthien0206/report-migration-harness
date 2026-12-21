"""Transform bindings are registered, and `render()` is pure and deterministic (SPEC 10).

Same job, same bytes: rendered twice into two folders, every file must be identical, so nothing may
depend on the folder it is written to.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from harness.core.config import load_config
from harness.core.project import Project
from harness.core.registry import discover_bindings, is_installed, load

ROOT = Path(__file__).resolve().parents[2]
STAGING = "tr.staging.sales.stg_salesdb__sales_order"
MART = "tr.mart.retail.monthly_net_revenue"
FACTORIES = {
    "plain_sql": "harness.bindings.transform.plain_sql.binding:PlainSqlBinding",
    "dbt": "harness.bindings.transform.dbt.binding:DbtBinding",
}
FULL = [info.name for info in discover_bindings("transform") if info.target_status == "full"]
INSTALLED = {info.name: is_installed(info) for info in discover_bindings("transform")}
PARAMS = [
    pytest.param(b, marks=pytest.mark.skipif(not INSTALLED[b], reason=f"{b} is not installed"))
    for b in FULL
]
PROFILE = {"name": "duckdb"}


def job_of(transform_id: str, binding: str) -> dict[str, Any]:
    module = importlib.import_module("harness.core.transform.job")
    job = module.compile_job(
        Project.load(ROOT), load_config(ROOT, {}), transform_id, binding=binding
    )
    data: dict[str, Any] = job.model_dump(mode="json")
    return data


def render(binding: str, out: Path, names: tuple[str, ...] = (STAGING, MART)) -> dict[str, bytes]:
    """Render jobs in build order, as one project: `{"jobs": [...]}`.

    The interface notes do not give the shape of this artifact; it is the one that
    `harness transform build` hands to a binding. `supports()` gets one job.
    """
    found = load("transform", binding)()
    found.render({"jobs": [job_of(name, binding) for name in names]}, PROFILE, out)
    return {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file()
    }


def test_both_bindings_are_full_and_implemented() -> None:
    found = {info.name: info for info in discover_bindings("transform")}
    assert len(FULL) >= 2
    for name, factory in FACTORIES.items():
        assert found[name].target_status == "full"
        assert found[name].implemented is True
        assert found[name].factory == factory


@pytest.mark.parametrize("binding", PARAMS)
def test_render_writes_the_same_bytes_twice(binding: str, tmp_path: Path) -> None:
    first = render(binding, tmp_path / "first")
    second = render(binding, tmp_path / "second")
    assert first, f"{binding} rendered nothing"
    assert second == first


@pytest.mark.parametrize("binding", PARAMS)
def test_validate_finds_nothing_in_what_render_wrote(binding: str, tmp_path: Path) -> None:
    render(binding, tmp_path)
    assert load("transform", binding)().validate(tmp_path) == []


@pytest.mark.parametrize("binding", PARAMS)
def test_render_keeps_the_logic_and_writes_the_business_timezone_as_a_literal(
    binding: str, tmp_path: Path
) -> None:
    """SPEC 7.1: renderers write `:business_timezone` into the SQL, never hidden in a binding."""
    texts = render(binding, tmp_path, (MART,))  # the staging SQL names the zone of its source
    sql = "\n".join(
        content.decode("utf-8") for name, content in texts.items() if name.endswith(".sql")
    )
    assert "1.1" in sql, "the VAT rule of RET-001 is not in the rendered SQL"
    assert "Asia/Ho_Chi_Minh" in sql, "`:business_timezone` was not written as a literal (D-047)"
    assert ":business_timezone" not in sql
