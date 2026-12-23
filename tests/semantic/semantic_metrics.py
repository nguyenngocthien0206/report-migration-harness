"""Synthetic metrics of every type over the example entity `orders`, with hand-computed fixtures.

Each fixture's description shows the arithmetic, so a reader can check the expected rows without
running anything. Days are in February 2026: 2026-02-01 is a Sunday, so its ISO week starts on
Monday 2026-01-26 and 2026-02-02 starts the next week.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from semantic_support import (
    EXAMPLE_PACK,
    PACK,
    add_metric,
    fixture,
    metric,
    order,
    read_yaml,
    with_root_catalog,
    write_yaml,
)

D1, D2, D3, D4, D5 = (f"2026-02-0{day}" for day in range(1, 6))

# Rows shared by the ratio and the derived metric.
MIXED = [
    order(1, D1, 30, status="pending"),
    order(2, D1, 70),
    order(3, D2, 0),
    order(4, D3, 50, status="pending", deleted=True),
    order(5, D5, 10, status="pending"),
    order(6, D5, -10),
]
MIXED_NOTE = (
    "Day 1: pending 30 of gross 100. Day 2: gross 0, no pending row. Day 3: pending 50 but its "
    "only order is deleted, so no gross row. Day 5: pending 10, gross 10 - 10 = 0."
)


def _definitions() -> dict[str, tuple[dict[str, Any], dict[str, dict[str, Any]]]]:
    """metric id -> (definition, fixtures by case)."""
    sum_amount = {"agg": "sum", "expr": "gross_amount_incl_tax"}
    count_orders = {"agg": "count", "expr": "order_id"}
    return {
        "gross_amount": (
            metric("gross_amount", "simple", measure=sum_amount, filters=["not is_deleted"]),
            {
                "two_days": fixture(
                    "Day 1: 10 + 20 = 30. Day 2 has only a deleted order: no row. Day 3: 7.",
                    [
                        order(1, D1, 10),
                        order(2, D1, 20),
                        order(3, D2, 5, deleted=True),
                        order(4, D3, 7),
                    ],
                    [{"order_date": D1, "gross_amount": 30}, {"order_date": D3, "gross_amount": 7}],
                ),
                "only_deleted": fixture(
                    "The only order is deleted: no row at all.",
                    [order(1, D1, 5, deleted=True)],
                    [],
                ),
                "zero_total": fixture(
                    "-10 + 10 = 0: a period with rows gives a row, even when its sum is 0.",
                    [order(1, D1, -10), order(2, D1, 10)],
                    [{"order_date": D1, "gross_amount": 0}],
                ),
            },
        ),
        "pending_amount": (
            metric("pending_amount", "simple", measure=sum_amount, filters=["status = 'pending'"]),
            {
                "basic": fixture(
                    "Only the pending order counts: 30.",
                    [order(1, D1, 30, status="pending"), order(2, D1, 70)],
                    [{"order_date": D1, "pending_amount": 30}],
                ),
            },
        ),
        "pending_share": (
            metric(
                "pending_share",
                "ratio",
                numerator="pending_amount",
                denominator="gross_amount",
                rounding={"decimals": 4, "apply": "after_aggregation"},
                unit="ratio",
            ),
            {
                "zero_and_missing_denominator": fixture(
                    MIXED_NOTE + " So 30 / 100 = 0.3, then null (0 / 0), null (no denominator),"
                    " null (10 / 0).",
                    MIXED,
                    [
                        {"order_date": D1, "pending_share": 0.3},
                        {"order_date": D2, "pending_share": None},
                        {"order_date": D3, "pending_share": None},
                        {"order_date": D5, "pending_share": None},
                    ],
                ),
                "rounded_after_division": fixture(
                    "1 / (1 + 2) = 0.33333..., rounded to 4 decimals: 0.3333.",
                    [order(1, D1, 1, status="pending"), order(2, D1, 2)],
                    [{"order_date": D1, "pending_share": 0.3333}],
                ),
            },
        ),
        "settled_amount": (
            metric(
                "settled_amount",
                "derived",
                expression="gross_amount - coalesce(pending_amount, 0)",
                unit="currency",
            ),
            {
                "missing_parts": fixture(
                    MIXED_NOTE + " So 100 - 30 = 70, 0 - 0 = 0, null - 50 = null, 0 - 10 = -10.",
                    MIXED,
                    [
                        {"order_date": D1, "settled_amount": 70},
                        {"order_date": D2, "settled_amount": 0},
                        {"order_date": D3, "settled_amount": None},
                        {"order_date": D5, "settled_amount": -10},
                    ],
                ),
            },
        ),
        "running_gross": (
            metric("running_gross", "cumulative", measure=sum_amount, filters=["not is_deleted"]),
            {
                "since_the_start": fixture(
                    "10, then 10 + 20 = 30; day 3 has only a deleted order: no row; then 30 + 40.",
                    [
                        order(1, D1, 10),
                        order(2, D2, 20),
                        order(3, D3, 99, deleted=True),
                        order(4, D4, 40),
                    ],
                    [
                        {"order_date": D1, "running_gross": 10},
                        {"order_date": D2, "running_gross": 30},
                        {"order_date": D4, "running_gross": 70},
                    ],
                ),
            },
        ),
        "gross_3d": (
            metric(
                "gross_3d",
                "cumulative",
                measure=sum_amount,
                window={"value": 3, "unit": "day"},
            ),
            {
                "trailing_window": fixture(
                    "Three days, the day itself included: day 1 = 10, day 2 = 10 + 20, day 4 = "
                    "20 + 40 (day 1 is out), day 5 = 40 + 50 (day 2 is out). Day 3: no row.",
                    [order(1, D1, 10), order(2, D2, 20), order(3, D4, 40), order(4, D5, 50)],
                    [
                        {"order_date": D1, "gross_3d": 10},
                        {"order_date": D2, "gross_3d": 30},
                        {"order_date": D4, "gross_3d": 60},
                        {"order_date": D5, "gross_3d": 90},
                    ],
                ),
            },
        ),
        "active_regions": (
            metric(
                "active_regions",
                "simple",
                measure={"agg": "count_distinct", "expr": "region"},
                grain="month",
            ),
            {
                "by_month": fixture(
                    "February: HN, HN, HCM = 2 distinct regions (3 rows). March: DN = 1.",
                    [
                        order(1, D1, region="HN"),
                        order(2, D2, region="HN"),
                        order(3, "2026-02-15", region="HCM"),
                        order(4, "2026-03-03", region="DN"),
                    ],
                    [
                        {"order_date": "2026-02-01", "active_regions": 2},
                        {"order_date": "2026-03-01", "active_regions": 1},
                    ],
                ),
            },
        ),
        "weekly_orders": (
            metric("weekly_orders", "simple", measure=count_orders, grain="week"),
            {
                "iso_weeks": fixture(
                    "Sunday 2026-02-01 is in the week of Monday 2026-01-26; Monday 02-02 and "
                    "Sunday 02-08 are in the week of 02-02.",
                    [order(1, D1), order(2, D2), order(3, "2026-02-08")],
                    [
                        {"order_date": "2026-01-26", "weekly_orders": 1},
                        {"order_date": "2026-02-02", "weekly_orders": 2},
                    ],
                ),
            },
        ),
        "settled_orders": (
            metric(
                "settled_orders",
                "simple",
                measure=count_orders,
                filters=["(status <> 'pending' or :include_pending)"],
                parameters={"include_pending": {"type": "boolean", "default": False}},
            ),
            {
                "default_leaves_pending_out": fixture(
                    "include_pending is false by default: fulfilled and cancelled count, 2.",
                    [
                        order(1, D1, status="pending"),
                        order(2, D1),
                        order(3, D1, status="cancelled"),
                    ],
                    [{"order_date": D1, "settled_orders": 2}],
                ),
            },
        ),
        "large_orders": (
            metric(
                "large_orders",
                "simple",
                measure=count_orders,
                filters=["gross_amount_incl_tax >= :min_amount"],
                parameters={"min_amount": {"type": "number", "default": 100}},
            ),
            {
                "at_the_threshold": fixture(
                    "min_amount is 100 by default: 100 and 150 count, 50 does not.",
                    [order(1, D1, 50), order(2, D1, 100), order(3, D1, 150)],
                    [{"order_date": D1, "large_orders": 2}],
                ),
            },
        ),
        "avg_amount": (
            metric(
                "avg_amount",
                "simple",
                measure={"agg": "avg", "expr": "gross_amount_incl_tax"},
                rounding={"decimals": 1, "apply": "after_aggregation"},
                unit="currency",
            ),
            {
                "rounded_mean": fixture(
                    "(1 + 2 + 2) / 3 = 1.666..., rounded to 1 decimal: 1.7.",
                    [order(1, D1, 1), order(2, D1, 2), order(3, D1, 2)],
                    [{"order_date": D1, "avg_amount": 1.7}],
                ),
            },
        ),
        "small_sum": (
            metric(
                "small_sum",
                "simple",
                measure=sum_amount,
                rounding={"decimals": 1, "apply": "after_aggregation"},
                unit="currency",
            ),
            {
                "round_after_sum": fixture(
                    "0.04 * 3 = 0.12, rounded after the sum: 0.1. Rounding each row gives 0.",
                    [order(1, D1, 0.04), order(2, D1, 0.04), order(3, D1, 0.04)],
                    [{"order_date": D1, "small_sum": 0.1}],
                ),
            },
        ),
        "largest_order": (
            metric(
                "largest_order", "simple", measure={"agg": "max", "expr": "gross_amount_incl_tax"}
            ),
            {
                "maximum": fixture(
                    "max(10, 30, 20) = 30.",
                    [order(1, D1, 10), order(2, D1, 30), order(3, D1, 20)],
                    [{"order_date": D1, "largest_order": 30}],
                ),
            },
        ),
        "orders_by_time": (
            metric(
                "orders_by_time",
                "simple",
                measure=count_orders,
                time_dimension="ordered_at",
            ),
            {
                "timestamps_by_day": fixture(
                    "Two timestamps of the same day give one day row: 2.",
                    [
                        dict(order(1, D1), ordered_at="2026-02-01T01:00:00"),
                        dict(order(2, D1), ordered_at="2026-02-01T23:30:00"),
                        dict(order(3, D2), ordered_at="2026-02-02T00:00:00"),
                    ],
                    [
                        {"ordered_at": D1, "orders_by_time": 2},
                        {"ordered_at": D2, "orders_by_time": 1},
                    ],
                ),
            },
        ),
    }


SYNTHETIC = _definitions()
TYPES = {metric_id: str(item[0]["type"]) for metric_id, item in SYNTHETIC.items()}


def synthetic_ref(metric_id: str) -> str:
    """`<pack>/<id>@1` of a synthetic metric."""
    return f"{EXAMPLE_PACK}/{metric_id}@1"


def add_timestamp_column(project: Path) -> None:
    """Give the copied `orders` entity a timestamp column (`ordered_at`) for day-grain tests."""
    path = project / PACK / "reference-contracts" / "orders.odcs.yaml"
    data = read_yaml(path)
    properties = data["schema"][0]["properties"]
    properties.append(
        {"name": "ordered_at", "logicalType": "timestamp", "description": "Order time, UTC."}
    )
    write_yaml(path, data)


def build_synthetic(project: Path) -> None:
    """Add every synthetic metric to a copy of the example project."""
    with_root_catalog(project)
    add_timestamp_column(project)
    for definition, fixtures in SYNTHETIC.values():
        add_metric(project, definition, fixtures)
