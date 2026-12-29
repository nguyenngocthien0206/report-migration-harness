"""What a real build writes down about its tables. An agent reads no table without it (Q-139)."""

from __future__ import annotations

from pathlib import Path

from estate_project import create

from harness.core.project import Project
from harness.core.transform.builds import UNFINISHED, digest_of, recorded

MART = "tr.mart.retail.monthly_net_revenue"
SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
STAGING = "tr.staging.sales.stg_salesdb__sales_order"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
PLACE = ("dev_marts", "mart_monthly_net_revenue")


def test_a_build_that_fails_leaves_the_table_unknown(tmp_path: Path) -> None:
    """The binding may have replaced the table before it failed, or not."""
    project = create(tmp_path / "project")
    project.json("ingest", "run", "ing.salesdb.sales_order").ok()

    def state() -> tuple[str, tuple[str, ...] | None]:
        loaded = Project.load(project.root)
        return digest_of(loaded, MART), recorded(loaded, *PLACE)

    assert state()[1] is None
    project.json("transform", "build", MART).ok()
    approved, noted = state()
    assert noted == (approved,)

    file = project.root / SQL
    good = file.read_text(encoding="utf-8")
    assert good.count("count(*)") == 1
    # The right type, and no region is a number.
    bad = "count(cast(region_code as integer))"
    file.write_text(good.replace("count(*)", bad), encoding="utf-8")
    failed = project.json("transform", "build", MART)
    assert "Conversion Error" in failed.text, failed.text
    assert "'HN'" not in failed.text, "the engine quotes the value, and an agent reads this"
    other = project.json("transform", "build", MART, "--binding", "dbt")
    assert other.code != 0
    assert "'HN'" not in other.text, other.text
    changed, noted = state()
    assert changed != approved
    assert set(noted or ()) == {approved, changed, UNFINISHED}

    file.write_text(good, encoding="utf-8")
    project.json("transform", "build", MART).ok()
    assert state() == (approved, (approved,))

    # Staging changes, the mart is built from it, and only staging goes back.
    file = project.root / STAGING_SQL
    good = file.read_text(encoding="utf-8")
    assert good.count("trim(region_code)") == 1
    changed = good.replace("trim(region_code)", "upper(trim(region_code))")
    file.write_text(changed, encoding="utf-8")
    project.json("transform", "build", MART, "--full-refresh").ok()
    now, noted = state()
    assert noted == (now,) != (approved,)
    file.write_text(good, encoding="utf-8")
    project.json("transform", "build", STAGING, "--full-refresh").ok()
    assert state() == (approved, noted), "the mart still holds what the other staging gave"
