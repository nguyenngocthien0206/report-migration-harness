"""Right and wrong reports for V14, over the real marts and the real workbooks of the demo.

Each pair shares its `report_parity` entry, so only the dataset or the aggregation differs: the
right one must give no finding and the wrong one an error. Both stand in one manifest, and one
verify checks them side by side. The reports of `reports/` are not used here, so a change of their
layout breaks nothing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

WORKBOOKS = "inventory/sources/workbooks/"
RETAIL = "target.retail.revenue-reporting/"
TELCO = "target.telco.subscriber-reporting/"
SUM = {"aggregation": "sum"}
BLOCK = "main/numbers"


@dataclass(frozen=True, slots=True)
class Report:
    """One report with one block, and the entry that compares it with the old workbook."""

    name: str  # of the entry; the report is `rpt.<domain>.v14_<name>`
    domain: str
    port: str
    select: str
    block: Mapping[str, Any]
    old: Mapping[str, Any]  # workbook, pivot or range, keys and values
    parameters: Sequence[Mapping[str, Any]] = ()
    chosen: Mapping[str, Any] = field(default_factory=dict)
    gating: bool = True

    @property
    def id(self) -> str:
        """The report id."""
        return f"rpt.{self.domain}.v14_{self.name}"

    @property
    def file(self) -> str:
        """Where its spec stands."""
        return f"reports/{self.domain}/v14_{self.name}.report.yaml"

    def spec(self) -> dict[str, Any]:
        """The report spec."""
        return {
            "id": self.id,
            "title_en": f"V14 {self.name}",
            "title_vi": f"V14 {self.name}",
            "owner": f"{self.domain}-owner@example.com",
            "audience": ["group:retail-analysts"],
            "replaces": [self.old["workbook"]],
            "parameters": [dict(item) for item in self.parameters],
            "datasets": [{"name": "numbers", "from": self.port, "select": self.select}],
            "pages": [
                {
                    "name": "main",
                    "title_en": "Numbers",
                    "title_vi": "Số liệu",
                    "blocks": [{"name": "numbers", "dataset": "numbers", **self.block}],
                }
            ],
            "refresh": {},
        }

    def entry(self) -> dict[str, Any]:
        """The `report_parity` entry."""
        given: dict[str, Any] = {"name": self.name, "report": self.id, "block": BLOCK, **self.old}
        if self.chosen:
            given["parameters"] = dict(self.chosen)
        reason = "Synthetic: the owner of the test accepts this difference."
        return given if self.gating else {**given, "gating": False, "reason": reason}


# --- RET-001: regions by month --------------------------------------------------------------------

REVENUE_SQL = """\
select report_month, region, net_revenue, order_count
from monthly_net_revenue
where report_month between '2026-01' and '2026-06'
"""
REVENUE_BLOCK = {
    "type": "pivot",
    "rows": ["region"],
    "columns": ["report_month"],
    "values": [{"field": "net_revenue", **SUM}, {"field": "order_count", **SUM}],
    "totals": {"rows": True, "columns": True},
}
REVENUE_OLD = {
    "workbook": f"{WORKBOOKS}Doanh thu theo thang.xlsx",
    "pivot": "pvtRevenue",
    "keys": {"Region": "region", "ReportMonth": "report_month"},
    "values": {"NetRevenue": "net_revenue", "OrderCount": "order_count"},
}


def revenue(name: str, select: str = REVENUE_SQL, *, gating: bool = True) -> Report:
    """The report of RET-001."""
    port = f"{RETAIL}monthly_net_revenue"
    return Report(name, "retail", port, select, REVENUE_BLOCK, REVENUE_OLD, gating=gating)


# A region that no order has. Its numbers are zero, so every total stays right.
EXTRA_ROW_SQL = f"{REVENUE_SQL}union all\nselect '2026-01', 'XX', 0, 0\n"

# --- RET-002: the best 20 products of a quarter ---------------------------------------------------

TOP_SQL = """\
select product_code, quantity_net, revenue_net
from top_products
where period_type = 'quarter' and period_start_date = date '2026-04-01'
  and rank_number <= :top_n
"""


def products(name: str, top_n: int) -> Report:
    """The report of RET-002 for the second quarter."""
    return Report(
        name,
        "retail",
        f"{RETAIL}top_products",
        TOP_SQL,
        {
            "type": "pivot",
            "rows": ["product_code"],
            "columns": [],
            "values": [{"field": "quantity_net", **SUM}, {"field": "revenue_net", **SUM}],
            "totals": {"rows": True, "columns": True},
        },
        {
            "workbook": f"{WORKBOOKS}Top san pham.xlsx",
            "pivot": "pvtProducts",
            "keys": {"ProductCode": "product_code"},
            "values": {"QuantityNet": "quantity_net", "RevenueNetVND": "revenue_net"},
        },
        parameters=[{"name": "top_n", "type": "integer", "default": 5}],
        chosen={"top_n": top_n},
    )


# --- RET-003: turnover by store -------------------------------------------------------------------

TURNOVER_SQL = """\
select store_code, cost_of_goods_sold, average_inventory_value, inventory_turnover
from inventory_turnover
where quarter_start_date = :quarter
"""
TURNOVER = ("cost_of_goods_sold", "average_inventory_value", "inventory_turnover")


def turnover(name: str, more: str = "", *, totals: bool = False) -> Report:
    """The report of RET-003 for the second quarter, as a table or as a pivot with totals."""
    pivot = {
        "type": "pivot",
        "rows": ["store_code"],
        "columns": [],
        "values": [{"field": column, **SUM} for column in TURNOVER],
        "totals": {"rows": False, "columns": True},
    }
    return Report(
        name,
        "retail",
        f"{RETAIL}inventory_turnover",
        TURNOVER_SQL + more,
        pivot if totals else {"type": "table"},
        {
            "workbook": f"{WORKBOOKS}Vong quay ton kho.xlsm",
            "range": {"sheet": "Bao cao", "area": "A1:F8"},
            "keys": {"StoreCode": "store_code"},
            "values": dict(zip(("CogsVND", "AvgInventoryVND", "Turnover"), TURNOVER, strict=True)),
            "omitted": {"StoreName": "It follows the code", "StoreStatus": "Always OPEN"},
        },
        parameters=[{"name": "quarter", "type": "date", "default": "2026-01-01"}],
        chosen={"quarter": "2026-04-01"},
    )


# --- TEL-001: revenue per user --------------------------------------------------------------------

ARPU_SQL = """\
select report_month, msisdn_prefix, revenue_thousand_vnd, average_daily_active_subscribers{arpu}
from arpu_monthly
where report_month between '2026-01' and '2026-06'
"""
ARPU = ("revenue_thousand_vnd", "average_daily_active_subscribers", "arpu_thousand_vnd")
RATIO = {"aggregation": "ratio", "numerator": ARPU[0], "denominator": ARPU[1]}


def arpu(name: str, *, summed: bool) -> Report:
    """The report of TEL-001. `summed` adds up the ARPU of the prefixes and of the months."""
    column = f",\n  safe_divide({ARPU[0]}, {ARPU[1]}) as {ARPU[2]}" if summed else ""
    return Report(
        name,
        "telco",
        f"{TELCO}arpu_monthly",
        ARPU_SQL.format(arpu=column),
        {
            "type": "pivot",
            "rows": ["report_month"],
            "columns": [],
            "values": [
                {"field": ARPU[0], **SUM},
                {"field": ARPU[1], **SUM},
                {"field": ARPU[2], **(SUM if summed else RATIO)},
            ],
            "totals": {"rows": False, "columns": True},
        },
        {
            "workbook": f"{WORKBOOKS}ARPU.xlsx",
            "pivot": "pvtArpu",
            "keys": {"ReportMonth": "report_month"},
            "values": dict(zip(("RevenueKVND", "AvgDailyActives", "ARPU"), ARPU, strict=True)),
        },
    )


# --- TEL-003: recharges by local day --------------------------------------------------------------

LOCAL_DAY = "recharge_date"
UTC_DAY = "cast(to_utc(recharge_hour_at, :business_timezone) as date)"


def recharges(name: str, day: str) -> Report:
    """The report of TEL-003, by the given day."""
    return Report(
        name,
        "telco",
        f"{TELCO}recharge_hourly",
        f"select {day} as recharge_day, channel, sum(recharge_amount) as recharge_amount\n"
        "from recharge_hourly\n"
        "where recharge_date between date '2026-01-01' and date '2026-06-30'\n"
        f"group by {day}, channel\n",
        {
            "type": "pivot",
            "rows": ["recharge_day"],
            "columns": ["channel"],
            "values": [{"field": "recharge_amount", **SUM}],
            "totals": {"rows": True, "columns": True},
        },
        {
            "workbook": f"{WORKBOOKS}Nap tien theo kenh.xlsx",
            "pivot": "pvtChannel",
            "keys": {"RechargeDate": "recharge_day", "Channel": "channel"},
            "values": {"AmountVND": "recharge_amount"},
        },
    )
