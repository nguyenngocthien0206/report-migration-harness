"""`harness verify RET-001` is green at the root, with committed evidence (`parity`, bullet 1, and
`industry-packs`, bullet 1: "V1 to V9 and V13 ... with V8 active").

The checks are those of every root migration (`root_support.RootChecks`); RET-002 and RET-003 have
files of their own. V8 was skipped here until `industry-packs` named the metrics of the mart. V9
compares the cases `h1_2026` and `feb_boundary` with the emulated oracle and with the workbook
snapshot (SPEC 6.6).
"""

from __future__ import annotations

from root_migrations import RET_001, ROOT
from root_support import RootChecks, committed


class TestRet001(RootChecks):
    """Monthly net revenue by region."""

    root = RET_001


def test_v13_has_exactly_the_recons_of_ret001() -> None:
    """Criterion 12 at the root. A control figure (L4) may come on top."""
    recons = committed(RET_001)["reconciliation"]["recons"]
    lower = {item["id"]: item["level"] for item in recons if item["level"] != "L4"}
    assert lower == {
        "rec.l0.salesdb.sales_order": "L0",
        "rec.l1.sales.stg_salesdb__sales_order": "L1",
        "rec.l2.retail.monthly_net_revenue": "L2",
    }


def test_l2_is_generated_and_no_longer_written_by_hand() -> None:
    """The metric gives it. A file with its id would take over without anybody noticing."""
    files = sorted((ROOT / "reconciliations").rglob("*.recon.yaml"))
    ids = [
        line.partition(":")[2].strip()
        for path in files
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("id:")
    ]
    assert len(ids) == len(files)
    assert "rec.l2.retail.monthly_net_revenue" not in ids
