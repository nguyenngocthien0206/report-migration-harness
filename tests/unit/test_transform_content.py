"""The RET-001 reference content committed by `transforms`: contracts, transforms and eval copies.

Expected values come from SPEC 5.6, 7.1, D-047 and `docs/examples`, written here by hand.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
IN_ORDERS = "catalog/contracts/input/in.sales.orders.odcs.yaml"
MART_CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
STAGING_SPEC = "transforms/staging/sales/stg_salesdb__sales_order.transform.yaml"
STAGING_SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
MART_SPEC = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
TRANSFORM_FILES = (STAGING_SPEC, STAGING_SQL, MART_SPEC, MART_SQL)
EVALS = ROOT / "evals" / "reference" / "RET-001"


def read(name: str) -> Any:
    path = ROOT / name
    assert path.is_file(), f"{name} is missing"
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def properties(contract: Any) -> list[tuple[str, str, bool]]:
    return [
        (p["name"], p["logicalType"], bool(p.get("required")))
        for p in contract["schema"][0]["properties"]
    ]


def custom(data: Any, key: str) -> Any:
    found = [item["value"] for item in data.get("customProperties", []) if item["property"] == key]
    return found[0] if found else None


def harness(*args: str) -> subprocess.CompletedProcess[str]:
    script = Path(sys.executable).parent / "harness"
    return subprocess.run(
        [str(script), *args, "--root", str(ROOT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def test_the_input_contract_describes_the_cleaned_orders() -> None:
    contract = read(IN_ORDERS)
    assert contract["id"] == "in.sales.orders"
    assert properties(contract) == [
        ("order_id", "integer", True),
        ("ordered_at", "timestamp", True),
        ("order_date", "date", True),
        ("region_code", "string", True),
        ("customer_id", "integer", True),
        ("gross_amount", "number", True),
        ("order_status", "string", True),
        ("is_deleted", "boolean", True),
    ]
    (amount,) = [p for p in contract["schema"][0]["properties"] if p["name"] == "gross_amount"]
    assert str(amount["physicalType"]).replace(" ", "").lower() == "decimal(18,2)"
    assert custom(contract, "harness.kind") == "in"
    assert custom(contract, "harness.transform") == "tr.staging.sales.stg_salesdb__sales_order"


def test_the_mart_contract_keeps_the_legacy_columns_and_the_business_timezone() -> None:
    contract = read(MART_CONTRACT)
    assert contract["id"] == "mart.retail.monthly_net_revenue"
    assert properties(contract) == [
        ("report_month", "string", True),
        ("region", "string", True),
        ("net_revenue", "number", True),
        ("order_count", "integer", True),
    ]
    revenue = contract["schema"][0]["properties"][2]
    assert "physicalType" not in revenue, "net_revenue keeps the typemap default DECIMAL(38,6)"
    duckdb = [s for s in contract.get("servers", []) if s["type"] == "duckdb"]
    assert [s["schema"] for s in duckdb] == ["marts"]
    assert custom(contract, "harness.kind") == "mart"
    assert custom(contract, "harness.businessTimezone") == "Asia/Ho_Chi_Minh"
    assert custom(contract, "harness.transform") == "tr.mart.retail.monthly_net_revenue"


def test_the_staging_transform_cleans_the_landing_table() -> None:
    spec = read(STAGING_SPEC)
    assert spec["id"] == "tr.staging.sales.stg_salesdb__sales_order"
    assert (spec["layer"], spec.get("pattern", "select")) == ("staging", "select")
    assert spec["output"] == {"contract": "in.sales.orders", "name": "stg_salesdb__sales_order"}
    assert list(spec["inputs"].values()) == ["land.sales.sales_order"]
    assert spec["sql"] == "stg_salesdb__sales_order.sql"
    assert (spec["materialization"], spec["grain"]) == ("view", ["order_id"])


def test_the_mart_transform_is_a_monthly_snapshot_of_the_staging_orders() -> None:
    spec = read(MART_SPEC)
    assert spec["id"] == "tr.mart.retail.monthly_net_revenue"
    assert (spec["layer"], spec["pattern"], spec["snapshot_period"]) == (
        "mart",
        "fact_periodic_snapshot",
        "month",
    )
    assert spec["output"] == {
        "contract": "mart.retail.monthly_net_revenue",
        "name": "mart_monthly_net_revenue",
    }
    assert list(spec["inputs"].values()) in (
        ["in.sales.orders"],
        ["tr.staging.sales.stg_salesdb__sales_order"],
    )
    assert spec["sql"] == "mart_monthly_net_revenue.sql"
    assert (spec["materialization"], spec["grain"]) == ("table", ["report_month", "region"])


def test_report_months_use_the_business_timezone_parameter() -> None:
    """SPEC 7.1, D-047: the month is local, and the zone comes from the contract, not the SQL."""
    sql = (ROOT / MART_SQL).read_text(encoding="utf-8")
    assert ":business_timezone" in sql
    assert "Asia/Ho_Chi_Minh" not in sql


@pytest.mark.parametrize("name", [STAGING_SQL, MART_SQL])
def test_the_sql_is_canonical(name: str) -> None:
    done = harness("sql", "check", str(ROOT / name), "--json")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("name", TRANSFORM_FILES)
def test_the_eval_reference_holds_an_identical_copy(name: str) -> None:
    """Same files, same layout under `evals/reference/RET-001/` (SPEC 17)."""
    inside = name.removeprefix("transforms/")
    copies = [
        path
        for path in sorted(EVALS.rglob(Path(name).name))
        if path.relative_to(EVALS).as_posix().endswith(inside)
    ]
    assert len(copies) == 1, f"{len(copies)} copies of {name} in {EVALS}"
    assert copies[0].read_bytes() == (ROOT / name).read_bytes()


@pytest.mark.parametrize("name", [IN_ORDERS, MART_CONTRACT])
def test_a_contract_copied_to_the_eval_reference_is_identical(name: str) -> None:
    for path in sorted(EVALS.rglob(Path(name).name)):
        assert path.read_bytes() == (ROOT / name).read_bytes(), path


def test_lint_stays_clean_with_the_new_content() -> None:
    done = harness("lint", "--json")
    assert done.returncode == 0, done.stdout + done.stderr
