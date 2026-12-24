"""The three retail migrations of this repository: their cases, measures and metrics, by hand.

`root_support.RootChecks` compares the committed evidence with them. The numbers come from the
golden answers of the demo estate, `tests/golden/legacy/<ID>/<case>.report.csv`.
"""

from __future__ import annotations

import csv
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))

from verify_support import folder_of  # noqa: E402

SNAPSHOT = "workbook_snapshot"  # compared as well when the manifest names one (SPEC 6.6)


@dataclass(frozen=True)
class Root:
    """One migration of this repository and what a green verify of it must show."""

    id: str
    mode: str  # the oracle of the manifest
    cases: dict[str, str]  # parity case -> golden report file
    measures: dict[str, str]  # legacy measure -> column of the golden file
    refs: frozenset[str]  # every metric that a mart column of the migration names
    contract: str
    keys: tuple[str, ...]
    attributes: tuple[str, ...] = ()
    snapshots: tuple[str, ...] = ()  # the cases also compared with the workbook
    # Measures whose target is rounded before it is added: allowed distance of a total per row.
    rounded: dict[str, Decimal] = field(default_factory=dict)

    @property
    def folder(self) -> str:
        """`migrations/<ID>-<name>`."""
        return folder_of(ROOT, self.id)

    @property
    def home(self) -> Path:
        """The committed evidence."""
        return ROOT / self.folder / "evidence"

    @property
    def entries(self) -> list[tuple[str, str]]:
        """Every parity result: case and oracle mode."""
        return [(case, self.mode) for case in self.cases] + [(c, SNAPSHOT) for c in self.snapshots]

    def diff(self, case: str, mode: str) -> str:
        """`diffs/<case>.csv` for the oracle of the manifest, `<case>.<mode>.csv` for the other."""
        return f"{case}.csv" if mode == self.mode else f"{case}.{mode}.csv"

    def golden(self, case: str) -> list[dict[str, str]]:
        """The answer of a case: what the business saw."""
        return golden_file(self.id, self.cases[case])

    def total(self, case: str, measure: str) -> Decimal:
        """The total of a measure in the golden answer."""
        column = self.measures[measure]
        return sum((Decimal(row[column]) for row in self.golden(case)), Decimal(0))


def golden_file(migration: str, name: str) -> list[dict[str, str]]:
    """The rows of `tests/golden/legacy/<ID>/<name>.report.csv`."""
    path = ROOT / "tests" / "golden" / "legacy" / migration / f"{name}.report.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


RET_001 = Root(
    id="RET-001",
    mode="emulated",
    cases={"h1_2026": "h1_2026", "feb_boundary": "feb_boundary"},
    measures={"NetRevenueRaw": "NetRevenue", "OrderCount": "OrderCount"},
    refs=frozenset({"retail-ecommerce/net_revenue@1", "retail-ecommerce/orders_count@1"}),
    contract="mart.retail.monthly_net_revenue",
    keys=("ReportMonth", "Region"),
    snapshots=("h1_2026", "feb_boundary"),
    rounded={"NetRevenueRaw": Decimal(1)},
)
RET_002 = Root(
    id="RET-002",
    mode="emulated",
    cases={"q2_2026": "q2_2026", "mar_2026_boundary": "mar_2026"},
    measures={name: name for name in ("QuantityNet", "RevenueNetVND", "RankNo")},
    refs=frozenset(
        f"retail-ecommerce/{name}@1"
        for name in ("units_sold", "gross_merchandise_value", "units_returned", "refund_amount")
    ),
    contract="mart.retail.top_products",
    keys=("ProductCode",),
    attributes=("ProductName", "CategoryCode"),
)
RET_003 = Root(
    id="RET-003",
    mode="snapshot",
    cases={"q2_2026": "2026q2"},
    measures={name: name for name in ("CogsVND", "AvgInventoryVND", "Turnover")},
    refs=frozenset(
        f"retail-ecommerce/{name}@1"
        for name in ("cost_of_goods_sold", "average_inventory_value", "inventory_turnover")
    ),
    contract="mart.retail.inventory_turnover",
    keys=("StoreCode",),
    attributes=("StoreName",),
)
ROOTS = {root.id: root for root in (RET_001, RET_002, RET_003)}
