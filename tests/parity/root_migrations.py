"""The migrations of this repository with a solution: their cases, measures and metrics, by hand.

`root_support.RootChecks` compares the committed evidence with them. The numbers come from the
golden answers of the demo estate, `tests/golden/legacy/<ID>/`: `<case>.report.csv` is what people
read, `<case>.oracle.csv` what the legacy object returned. The retail workbooks keep the grain of
the object, so their reports are the answer of a case. The telco workbooks add prefixes and hours
up, so there it is the legacy rows after the postfilter and the `legacy_expr` of the manifest. The
first marketing workbook adds two columns at the grain of the procedure, and the macro of the second
removes orders that are there twice before a pivot adds them up.
"""

from __future__ import annotations

import csv
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "verify"))

from estate_support import built  # noqa: E402
from verify_support import folder_of  # noqa: E402

from estate.catalog import Case  # noqa: E402
from estate.expected_marketing import spend_report  # noqa: E402

type Row = dict[str, str]
type Answer = Literal["report", "oracle"]  # which golden file

SNAPSHOT = "workbook_snapshot"  # compared as well when the manifest names one (SPEC 6.6)


def unchanged(row: Row) -> Row | None:
    """The golden row is what the case compares."""
    return row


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
    answer: Answer = "report"
    # What the manifest does to a legacy row: the postfilter (None: left out) and `legacy_expr`.
    prepared: Callable[[Row], Row | None] = unchanged
    unique: tuple[str, ...] = ()  # `legacy.oracle.deduplicate`: one row per value of these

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

    def golden(self, case: str) -> list[Row]:
        """The answer of a case at the grain of the parity keys."""
        rows = golden_file(self.id, self.cases[case], self.answer)
        if self.unique:
            once: dict[tuple[str, ...], Row] = {}
            for row in rows:
                key = tuple(row[name] for name in self.unique)
                assert once.setdefault(key, row) == row, f"the rows of {key} differ"
            rows = list(once.values())
        return [kept for row in rows if (kept := self.prepared(row)) is not None]

    def total(self, case: str, measure: str) -> Decimal:
        """The total of a measure in the golden answer."""
        column = self.measures[measure]
        return sum((Decimal(row[column]) for row in self.golden(case)), Decimal(0))


# Cases without a golden file: the answer comes from `demo/estate/expected_marketing.py`, which
# `tests/estate/test_expected.py` holds against the golden files of the other months.
COMPUTED = {
    "MKT-001": {"jan_2026": "2026-01", "mar_2026": "2026-03", "may_2026": "2026-05"},
}


def computed(month: str) -> list[Row]:
    """The report of MKT-001 for a month, as text like a golden file."""
    table = spend_report(built(), Case("computed", {"Month": month}), frozenset())
    return [
        {name: "" if v is None else str(v) for name, v in zip(table.columns, row, strict=True)}
        for row in table.rows
    ]


def golden_file(migration: str, name: str, answer: Answer = "report") -> list[Row]:
    """The rows of `tests/golden/legacy/<ID>/<name>.<answer>.csv`, or the computed ones."""
    if month := COMPUTED.get(migration, {}).get(name):
        return computed(month)
    path = ROOT / "tests" / "golden" / "legacy" / migration / f"{name}.{answer}.csv"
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


TEST_SIMS = ("840098", "840099")  # the sheet `SIM test` of the workbook of TEL-001


def without_test_sims_in_thousand_vnd(row: Row) -> Row | None:
    """The postfilter of TEL-001 and `RevenueVND / 1000`, what the workbook does to the rows."""
    if row["MsisdnPrefix"] in TEST_SIMS:
        return None
    return row | {"RevenueVND": str(Decimal(row["RevenueVND"]) / 1000)}


TEL_001 = Root(
    id="TEL-001",
    mode="emulated",
    cases={"h1_2026": "h1_2026", "feb_boundary": "feb_boundary"},
    measures={name: name for name in ("RevenueVND", "AvgDailyActives")},
    refs=frozenset(
        f"telco/{name}@1"
        for name in (
            "usage_revenue",
            "active_subscriber_days",
            "average_daily_active_subscribers",
            "arpu",
        )
    ),
    contract="mart.telco.arpu_monthly",
    keys=("ReportMonth", "MsisdnPrefix"),
    answer="oracle",
    prepared=without_test_sims_in_thousand_vnd,
)
TEL_002 = Root(
    id="TEL-002",
    mode="emulated",
    cases={"jun_2026": "jun_2026", "feb_2026_boundary": "feb_2026"},
    measures={name: name for name in ("ActiveAtStart", "ChurnedCount", "ChurnRate")},
    refs=frozenset(
        f"telco/{name}@1"
        for name in ("opening_active_subscribers", "churned_subscribers", "churn_rate")
    ),
    contract="mart.telco.churn_monthly",
    keys=("MonthEnd", "SubscriptionType"),
    answer="oracle",
)
TEL_003 = Root(
    id="TEL-003",
    mode="emulated",
    cases={"h1_2026": "h1_2026", "first_of_june_boundary": "first_of_june"},
    measures={name: name for name in ("RechargeCount", "AmountVND")},
    refs=frozenset({"telco/recharge_count@1", "telco/recharge_amount@1"}),
    contract="mart.telco.recharge_hourly",
    keys=("RechargeHourUtc", "Channel"),
    answer="oracle",
)


def without_roas_is_zero(row: Row) -> Row:
    """ROAS is an empty cell without spend, and counts as nothing in a total."""
    return row | {"ROAS": row["ROAS"] or "0"}


MKT_001 = Root(
    id="MKT-001",
    mode="emulated",
    cases={"jun_2026": "jun_2026", "feb_2026_boundary": "feb_2026"}
    | {name: name for name in COMPUTED["MKT-001"]},
    measures={name: name for name in ("SpendUSD", "RevenueVND", "SpendVND", "ROAS")},
    refs=frozenset(f"marketing/{name}@1" for name in ("ad_spend", "attributed_revenue", "roas")),
    contract="mart.marketing.campaign_roas_monthly",
    keys=("SpendMonth", "CampaignCode"),
    attributes=("CampaignName", "StatusCode"),
    prepared=without_roas_is_zero,
)
MKT_002 = Root(
    id="MKT-002",
    mode="emulated",
    cases={"h1_2026": "h1_2026", "feb_boundary": "feb_boundary"},
    measures={"RevenueVND": "RevenueVND"},
    refs=frozenset(f"marketing/{name}@1" for name in ("conversions", "conversion_revenue")),
    contract="mart.marketing.order_channels",
    keys=("OrderID", "ConversionDate", "Channel"),
    answer="oracle",
    unique=("OrderID",),
)
RETAIL = {root.id: root for root in (RET_001, RET_002, RET_003)}
TELCO = {root.id: root for root in (TEL_001, TEL_002, TEL_003)}
MARKETING = {root.id: root for root in (MKT_001, MKT_002)}
ROOTS = RETAIL | TELCO | MARKETING
