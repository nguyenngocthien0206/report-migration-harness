"""Synthetic ratio and derived metrics that are coarser than their parts, computed by hand.

The parts are daily (or weekly) and read two entities with different time columns: `orders` by
`order_date` and `returns` by `return_date`. Every fixture says how a plausible wrong
implementation differs: adding or averaging finer results, rounding a part before the new
aggregation, or adding distinct counts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from semantic_support import (
    EXAMPLE_PACK,
    PACK,
    add_metric,
    metric,
    order,
    with_root_catalog,
    write_yaml,
)

RETURNS_CONTRACT = f"{PACK}/reference-contracts/returns.odcs.yaml"
WHOLE = {"decimals": 0, "apply": "after_aggregation"}
PERIOD = "period_start"

type Definition = tuple[dict[str, Any], dict[str, dict[str, Any]]]


def back(return_id: int, day: str, quantity: int) -> dict[str, Any]:
    """One row of the entity `returns`."""
    return {"return_id": return_id, "return_date": day, "quantity": quantity}


def case(
    description: str,
    expected: Sequence[Mapping[str, Any]],
    *,
    orders: Sequence[Mapping[str, Any]] | None = None,
    returns: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """A fixture over one or both entities."""
    inputs = {"orders": orders, "returns": returns}
    return {
        "description": description,
        "inputs": {k: [dict(row) for row in v] for k, v in inputs.items() if v is not None},
        "expected": [dict(row) for row in expected],
        "tolerance": {"abs": 0},
    }


def by(time: str, name: str, values: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Expected rows: period start -> value."""
    return [{time: period, name: value} for period, value in values.items()]


PARTS: dict[str, dict[str, Any]] = {
    # 0.4 a day rounds to 0, so a part that is rounded per day before it is added is visible.
    "day_amount": metric(
        "day_amount",
        "simple",
        measure={"agg": "sum", "expr": "gross_amount_incl_tax"},
        filters=["not is_deleted"],
        rounding=WHOLE,
    ),
    "day_orders": metric(
        "day_orders",
        "simple",
        measure={"agg": "count", "expr": "order_id"},
        filters=["not is_deleted"],
    ),
    "day_regions": metric(
        "day_regions", "simple", measure={"agg": "count_distinct", "expr": "region"}
    ),
    "week_orders": metric(
        "week_orders", "simple", grain="week", measure={"agg": "count", "expr": "order_id"}
    ),
    "day_returned": metric(
        "day_returned",
        "simple",
        entity="returns",
        time_dimension="return_date",
        measure={"agg": "sum", "expr": "quantity"},
    ),
    # A daily ratio with its own rounding: a part that has parts.
    "day_ticket": metric(
        "day_ticket", "ratio", numerator="day_amount", denominator="day_orders", rounding=WHOLE
    ),
}

COARSE: dict[str, Definition] = {
    "month_amount_per_region": (
        metric(
            "month_amount_per_region",
            "ratio",
            numerator="day_amount",
            denominator="day_regions",
            grain="month",
        ),
        {
            "recomputed_from_rows": case(
                "January: 0.4 + 0.4 + 0.4 + 2.0 = 3.2, rounded after the month: 3. Regions HN, HN, "
                "HCM, HCM are 2 distinct, so 3 / 2 = 1.5. Rounding each day gives 0 + 0 + 0 + 2 = "
                "2, and adding the daily distinct counts gives 4. February: 5 / 1 = 5.",
                by("order_date", "month_amount_per_region", {"2026-01-01": 1.5, "2026-02-01": 5}),
                orders=[
                    order(1, "2026-01-05", 0.4, region="HN"),
                    order(2, "2026-01-06", 0.4, region="HN"),
                    order(3, "2026-01-20", 0.4, region="HCM"),
                    order(4, "2026-01-31", 2.0, region="HCM"),
                    order(5, "2026-02-01", 5, region="DN"),
                ],
            ),
        },
    ),
    "month_returns_per_order": (
        metric(
            "month_returns_per_order",
            "ratio",
            numerator="day_returned",
            denominator="day_orders",
            grain="month",
            time_dimension=PERIOD,
            unit="ratio",
        ),
        {
            "each_part_by_its_own_date": case(
                "January: 4 orders and a return of 1: 1 / 4 = 0.25. February: 2 orders and returns "
                "of 2 + 1 = 3, although both were bought in January: 3 / 2 = 1.5. Daily ratios "
                "have no day in common, so nothing can be averaged.",
                by(PERIOD, "month_returns_per_order", {"2026-01-01": 0.25, "2026-02-01": 1.5}),
                orders=[
                    *(order(n, f"2026-01-1{n}") for n in range(1, 5)),
                    order(5, "2026-02-01"),
                    order(6, "2026-02-28"),
                ],
                returns=[
                    back(1, "2026-01-31", 1),
                    back(2, "2026-02-02", 2),
                    back(3, "2026-02-27", 1),
                ],
            ),
            "one_part_or_a_zero_denominator": case(
                "January: only returns, no denominator: null. February: only orders, no "
                "numerator: null. March: the only order is deleted, so again only returns: null. "
                "April: 2 / 1.",
                by(
                    PERIOD,
                    "month_returns_per_order",
                    {"2026-01-01": None, "2026-02-01": None, "2026-03-01": None, "2026-04-01": 2},
                ),
                orders=[
                    order(1, "2026-02-10"),
                    order(2, "2026-03-10", deleted=True),
                    order(3, "2026-04-30"),
                ],
                returns=[
                    back(1, "2026-01-10", 1),
                    back(2, "2026-03-10", 1),
                    back(3, "2026-04-01", 2),
                ],
            ),
            "no_rows": case(
                "Nothing sold and nothing returned: no row.", [], orders=[], returns=[]
            ),
        },
    ),
    "month_returns_per_amount": (
        metric(
            "month_returns_per_amount",
            "ratio",
            numerator="day_returned",
            denominator="day_amount",
            grain="month",
            time_dimension=PERIOD,
            unit="ratio",
        ),
        {
            "amounts_cancel_out": case(
                "January: -10 + 10 = 0 over the month, although no day is 0: 3 / 0 is null. "
                "February: 0.4 rounds to 0: null too. March: 3 / 6 = 0.5.",
                by(
                    PERIOD,
                    "month_returns_per_amount",
                    {"2026-01-01": None, "2026-02-01": None, "2026-03-01": 0.5},
                ),
                orders=[
                    order(1, "2026-01-02", -10),
                    order(2, "2026-01-03", 10),
                    order(3, "2026-02-03", 0.4),
                    order(4, "2026-03-03", 6),
                ],
                returns=[back(n, f"2026-0{n}-15", 3) for n in (1, 2, 3)],
            ),
        },
    ),
    "quarter_score": (
        metric(
            "quarter_score",
            "derived",
            expression="day_ticket * 2 + coalesce(day_returned, 0)",
            grain="quarter",
            time_dimension=PERIOD,
        ),
        {
            "nested_ratio_is_recomputed": case(
                "First quarter: the ticket is (10 + 20 + 91) / 3 = 40.33, rounded: 40; returns 5 + "
                "1 = 6; so 40 * 2 + 6 = 86. Daily tickets are 15 and 91: their mean 53 gives 112, "
                "their sum 106 gives 218. Second quarter: no order, so the ticket is null, and "
                "null * 2 + 100 is null. Third quarter: 7 * 2 + 0 = 14.",
                by(
                    PERIOD,
                    "quarter_score",
                    {"2026-01-01": 86, "2026-04-01": None, "2026-07-01": 14},
                ),
                orders=[
                    order(1, "2026-01-05", 10),
                    order(2, "2026-01-05", 20),
                    order(3, "2026-03-31", 91),
                    order(4, "2026-09-30", 7),
                ],
                returns=[
                    back(1, "2026-02-02", 5),
                    back(2, "2026-03-31", 1),
                    back(3, "2026-04-01", 100),
                ],
            ),
        },
    ),
    "month_share_of_weekly": (
        metric(
            "month_share_of_weekly",
            "ratio",
            numerator="week_orders",
            denominator="day_regions",
            grain="month",
        ),
        {
            "a_week_across_two_months": case(
                "2026-02-01 is a Sunday of the week that starts on Monday 2026-01-26. By month it "
                "is February: January has 1 order in 1 region, February 2 orders in 1 region. "
                "Taking the month of the week's start would give January 2.",
                by("order_date", "month_share_of_weekly", {"2026-01-01": 1, "2026-02-01": 2}),
                orders=[
                    order(1, "2026-01-31"),
                    order(2, "2026-02-01"),
                    order(3, "2026-02-02"),
                ],
            ),
        },
    ),
    "year_orders_twice": (
        metric("year_orders_twice", "derived", expression="week_orders * 2", grain="year"),
        {
            "two_years": case(
                "2025-12-31 and 2026-01-01 are in the same ISO week, but in different years: 1 "
                "and 2 orders, times 2.",
                by("order_date", "year_orders_twice", {"2025-01-01": 2, "2026-01-01": 4}),
                orders=[
                    order(1, "2025-12-31"),
                    order(2, "2026-01-01"),
                    order(3, "2026-12-31"),
                ],
            ),
        },
    ),
    # The parts on their own keep their grain and their rounding.
    "day_ticket": (
        PARTS["day_ticket"],
        {
            "stays_daily": case(
                "10 + 20 over 2 orders = 15; 0.4 rounds to 0, over 1 order = 0.",
                by("order_date", "day_ticket", {"2026-01-05": 15, "2026-01-06": 0}),
                orders=[
                    order(1, "2026-01-05", 10),
                    order(2, "2026-01-05", 20),
                    order(3, "2026-01-06", 0.4),
                ],
            ),
        },
    ),
}


def coarse_ref(metric_id: str) -> str:
    """`<pack>/<id>@1` of a metric of this module."""
    return f"{EXAMPLE_PACK}/{metric_id}@1"


def build_parts(project: Path) -> None:
    """Add the entity `returns` and the daily and weekly parts to a copy of the example project."""
    with_root_catalog(project)
    columns = {"return_id": "integer", "return_date": "date", "quantity": "integer"}
    contract = {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": "ref.retail-ecommerce.returns",
        "name": "returns",
        "version": "1.0.0",
        "status": "active",
        "schema": [
            {
                "name": "returns",
                "physicalType": "table",
                "properties": [
                    {"name": name, "logicalType": kind, "required": True}
                    for name, kind in columns.items()
                ],
            }
        ],
    }
    write_yaml(project / RETURNS_CONTRACT, contract)
    for name, definition in PARTS.items():
        if name not in COARSE:
            add_metric(project, definition, {})


def build_coarse(project: Path) -> None:
    """Add every metric of this module to a copy of the example project."""
    build_parts(project)
    for definition, fixtures in COARSE.values():
        add_metric(project, definition, fixtures)
