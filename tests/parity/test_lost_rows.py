"""Rows that a mart loses outside the parity cases are found by the reconciliations (SPEC 25).

Parity compares March and 2026Q2 of RET-002, and 2026Q2 of RET-003. "Numbers are conserved at every
hop" (SPEC 25), so V13 has to see what happens to the other periods, at every step from staging to
the mart. Each case loses rows of the first quarter only, and nothing before V13 notices.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from estate_project import Project, Results, parallel

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))

from verify_support import copy, evidence, statuses, verify, workspace  # noqa: E402

LAST_JOIN = "left join stores as s on l.store_id = s.store_id\n"
COUNTS = """    from stock_counts
    where date_add('day', 1, count_date) = date_trunc("""
CLOSING = """    from stock_counts
    where date_add('day', 1, count_date) = date_add("""
RETURN_LINE = "        and r.line_number = l.line_number\n"
QUARTERS = """        amount
    from movements
),

totals"""
SALES = """    from order_lines
    where order_status <> 'cancelled'"""
# Name -> migration, transform, the text to replace, its replacement, and the recon that fails.
LOST: dict[str, tuple[str, str, str, str, str]] = {
    "order lines after the join": (
        "RET-003",
        "transforms/intermediate/sales/int_order_lines.sql",
        LAST_JOIN,
        LAST_JOIN + "where o.order_date >= date '2026-04-01'\n",
        "rec.l2.sales.order_lines",
    ),
    "opening stock": (
        "RET-003",
        "transforms/intermediate/inventory/int_quarterly_stock.sql",
        COUNTS,
        COUNTS.replace("where ", "where count_date >= date '2026-01-01'\n        and "),
        "rec.l2.inventory.quarterly_stock_opening",
    ),
    "closing stock": (
        "RET-003",
        "transforms/intermediate/inventory/int_quarterly_stock.sql",
        CLOSING,
        CLOSING.replace("where ", "where count_date >= date '2026-04-01'\n        and "),
        "rec.l2.inventory.quarterly_stock_closing",
    ),
    "returns after the join": (
        "RET-002",
        "transforms/intermediate/sales/int_returns.sql",
        RETURN_LINE,
        RETURN_LINE + "where r.return_date >= date '2026-03-01'\n",
        "rec.l2.sales.returns",
    ),
    "quarters of the ranking": (
        "RET-002",
        "transforms/mart/retail/mart_top_products.sql",
        QUARTERS,
        QUARTERS.replace(
            "movements\n", "movements\n    where movement_date >= date '2026-04-01'\n"
        ),
        "rec.l2.retail.top_products_quarters",
    ),
    "sales in the ranking": (
        "RET-002",
        "transforms/mart/retail/mart_top_products.sql",
        SALES,
        SALES.replace("where ", "where order_date >= date '2026-03-01'\n        and "),
        "rec.l2.retail.top_products_months",
    ),
}


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, dict[str, Any]]]:
    """The evidence of a verify on a copy for each case."""
    for pristine in workspace(tmp_path_factory, "lost-rows"):

        def run(name: str, pristine: Project = pristine) -> dict[str, Any]:
            migration, path, old, new, _ = LOST[name]
            project = copy(pristine, name.replace(" ", "-"))
            file = project.root / path
            text = file.read_text(encoding="utf-8")
            assert text.count(old) == 1, f"{path} changed: adapt this test"
            file.write_text(text.replace(old, new), encoding="utf-8")
            return evidence(project, verify(project, migration=migration), migration)

        yield parallel({name: (lambda name=name: run(name)) for name in LOST}, workers=3)


@pytest.mark.parametrize("name", LOST)
def test_only_the_reconciliation_notices_and_it_does(
    runs: Results[str, dict[str, Any]], name: str
) -> None:
    found = runs[name]
    failed = [step for step, status in statuses(found).items() if status == "fail"]
    assert failed == ["V13"]
    recons = {item["id"]: item["passed"] for item in found["reconciliation"]["recons"]}
    assert recons[LOST[name][4]] is False
