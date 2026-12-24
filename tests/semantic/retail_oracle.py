"""The metrics of `retail-ecommerce` computed a second time, in Python and without SQL.

The formula and the fixtures of a pack metric come from the same hand, so a wrong idea can be in
both and every binding agrees with it. These functions are written from the definitions of the
problem (`industry-packs`, SPEC 15.4) and never read the metric's SQL: only its fixture inputs.

Values are exact fractions; a value is rounded once, after its aggregation, half away from zero.
A part of a ratio is rounded at the grain of the ratio, after its own aggregation.

A period has a row when one of the parts has a qualifying row in it. A part without a row is
unknown, so the result is null, and so is a division by 0. Where nothing happened the numerator is
0, not unknown (owner, 2026-12-24): a month with sales and no return has a return rate of 0, and a
quarter with stock and no sale has a turnover of 0. In the same way a day with visits and no order
converts 0 of them, and a quarter with a stock count and no sale sold 0.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Any

type Row = Mapping[str, Any]
type Inputs = Mapping[str, Sequence[Row]]
type Series = dict[str, Fraction | None]

TIMES = {
    "orders": "order_date",
    "order_lines": "order_date",
    "returns": "return_date",
    "inventory_snapshots": "quarter_start",
    "web_sessions": "session_date",
}
DAYS_IN_PERIOD = 90


def exact(value: Any) -> Fraction:
    """A fixture value without the noise of a float."""
    return Fraction(Decimal(str(value)))


def rounded(value: Fraction, decimals: int) -> Fraction:
    """Round half away from zero, as the databases round decimals."""
    step = Fraction(1, 10**decimals)
    sign = -1 if value < 0 else 1
    steps = Decimal(abs(value) / step // Fraction(1, 10**9)).scaleb(-9)
    return sign * int(steps.to_integral_value(ROUND_HALF_UP)) * step


def period(day: Any, grain: str) -> str:
    """The first day of the period of a date."""
    found = dt.date.fromisoformat(str(day))
    if grain == "month":
        found = found.replace(day=1)
    elif grain == "quarter":
        found = found.replace(month=(found.month - 1) // 3 * 3 + 1, day=1)
    else:
        assert grain == "day", grain
    return found.isoformat()


def total(
    inputs: Inputs,
    entity: str,
    grain: str,
    counts: Callable[[Row], bool],
    value: Callable[[Row], Fraction | None],
    decimals: int | None = None,
) -> Series:
    """Add a value per period over the rows that count. No such row, no period."""
    groups: dict[str, list[Fraction | None]] = {}
    for row in inputs.get(entity, []):
        if counts(row):
            groups.setdefault(period(row[TIMES[entity]], grain), []).append(value(row))
    found: Series = {}
    for start, values in groups.items():
        known = [item for item in values if item is not None]
        if not known:
            found[start] = None
            continue
        added = sum(known, Fraction(0))
        found[start] = added if decimals is None else rounded(added, decimals)
    return found


def placed(row: Row) -> bool:
    """The order was not cancelled and not deleted. An unknown status or flag does not count."""
    return row.get("status") not in (None, "cancelled") and row.get("is_deleted") is False


def number(name: str) -> Callable[[Row], Fraction | None]:
    """A column as an exact number."""
    return lambda row: None if row.get(name) is None else exact(row[name])


def one(_: Row) -> Fraction:
    """Count the row."""
    return Fraction(1)


def product(row: Row, *names: str) -> Fraction | None:
    """The columns multiplied, unknown when one of them is."""
    found = Fraction(1)
    for name in names:
        if row.get(name) is None:
            return None
        found *= exact(row[name])
    return found


# --- the simple metrics, at any grain -------------------------------------------------------------


def net_revenue(inputs: Inputs, grain: str = "day") -> Series:
    """Order totals without the tax of each order, whole after the sum. Pending orders count."""

    def net(row: Row) -> Fraction | None:
        if row.get("gross_amount_incl_tax") is None or row.get("tax_rate") is None:
            return None
        return exact(row["gross_amount_incl_tax"]) / (1 + exact(row["tax_rate"]))

    return total(inputs, "orders", grain, placed, net, 0)


def orders_count(inputs: Inputs, grain: str = "day") -> Series:
    return total(inputs, "orders", grain, placed, one)


def gross_merchandise_value(inputs: Inputs, grain: str = "day") -> Series:
    """Line totals with tax. Cancelled orders are out unless a parameter says otherwise."""
    return total(inputs, "order_lines", grain, placed, number("line_amount_incl_tax"), 2)


def units_sold(inputs: Inputs, grain: str = "day") -> Series:
    return total(inputs, "order_lines", grain, placed, number("quantity"))


def cost_of_goods_sold(inputs: Inputs, grain: str = "day") -> Series:
    """What the goods of each line cost. What came back is not deducted."""
    return total(
        inputs, "order_lines", grain, placed, lambda row: product(row, "quantity", "unit_cost"), 2
    )


def units_returned(inputs: Inputs, grain: str = "day") -> Series:
    """By the day the goods came back."""
    return total(inputs, "returns", grain, placed, number("quantity"))


def refund_amount(inputs: Inputs, grain: str = "day") -> Series:
    return total(inputs, "returns", grain, placed, number("refund_amount_incl_tax"), 2)


def average_inventory_value(inputs: Inputs, grain: str = "quarter") -> Series:
    """The mean of the stock value on the day before the quarter and on its last day."""

    def mean(row: Row) -> Fraction | None:
        opening = product(row, "opening_quantity", "opening_unit_cost")
        closing = product(row, "closing_quantity", "closing_unit_cost")
        return None if opening is None or closing is None else (opening + closing) / 2

    return total(inputs, "inventory_snapshots", grain, lambda _: True, mean, 2)


def closing_inventory_units(inputs: Inputs, grain: str = "quarter") -> Series:
    return total(inputs, "inventory_snapshots", grain, lambda _: True, number("closing_quantity"))


def by_a_person(row: Row) -> bool:
    return row.get("is_bot") is False


def web_sessions_count(inputs: Inputs, grain: str = "day") -> Series:
    return total(inputs, "web_sessions", grain, by_a_person, one)


def converted_sessions_count(inputs: Inputs, grain: str = "day") -> Series:
    """Visits with an order. A day with visits of people and no order has 0."""
    return total(
        inputs,
        "web_sessions",
        grain,
        by_a_person,
        lambda row: Fraction(1 if row.get("has_order") is True else 0),
    )


# --- ratio and derived metrics --------------------------------------------------------------------


def divided(above: Series, below: Series, decimals: int, times: int = 1) -> Series:
    """One series over another, per period that one of them has."""
    found: Series = {}
    for start in above.keys() | below.keys():
        top, bottom = above.get(start), below.get(start)
        found[start] = (
            None if top is None or not bottom else rounded(top * times / bottom, decimals)
        )
    return found


def average_order_value(inputs: Inputs) -> Series:
    return divided(net_revenue(inputs), orders_count(inputs), 0)


def basket_size(inputs: Inputs) -> Series:
    return divided(units_sold(inputs), orders_count(inputs), 4)


def conversion_rate(inputs: Inputs) -> Series:
    return divided(converted_sessions_count(inputs), web_sessions_count(inputs), 4)


def none_is_zero(above: Series, below: Series) -> Series:
    """The numerator with 0 for every period that only the denominator has."""
    return {start: above.get(start) or Fraction(0) for start in above.keys() | below.keys()}


def return_rate(inputs: Inputs) -> Series:
    sold = units_sold(inputs, "month")
    return divided(none_is_zero(units_returned(inputs, "month"), sold), sold, 4)


def inventory_turnover(inputs: Inputs) -> Series:
    stock = average_inventory_value(inputs)
    return divided(none_is_zero(cost_of_goods_sold(inputs, "quarter"), stock), stock, 4)


def stock_cover_days(inputs: Inputs) -> Series:
    cost = cost_of_goods_sold(inputs, "quarter")
    return divided(average_inventory_value(inputs), cost, 1, DAYS_IN_PERIOD)


def sell_through_rate(inputs: Inputs) -> Series:
    """Sold units over sold units plus what is left at the end of the quarter."""
    sold, left = units_sold(inputs, "quarter"), closing_inventory_units(inputs)
    found: Series = {}
    for start in sold.keys() | left.keys():
        rest, units = left.get(start), sold.get(start) or Fraction(0)
        known = rest is not None and units + rest != 0
        found[start] = rounded(units / (units + rest), 4) if known and rest is not None else None
    return found


METRICS: dict[str, Callable[[Inputs], Series]] = {
    item.__name__: item
    for item in (
        average_inventory_value,
        average_order_value,
        basket_size,
        closing_inventory_units,
        conversion_rate,
        converted_sessions_count,
        cost_of_goods_sold,
        gross_merchandise_value,
        inventory_turnover,
        net_revenue,
        orders_count,
        refund_amount,
        return_rate,
        sell_through_rate,
        stock_cover_days,
        units_returned,
        units_sold,
        web_sessions_count,
    )
}


def expected_rows(metric: str, inputs: Inputs) -> Series:
    """The value of a metric per period start."""
    return dict(sorted(METRICS[metric](inputs).items()))


def as_series(rows: Iterable[Row], time: str, metric: str) -> Series:
    """The `expected` rows of a fixture as period start -> value; a period may be there once."""
    found: Series = {}
    for row in rows:
        assert set(row) == {time, metric}, row
        start = str(row[time])
        assert start not in found, f"two rows for {start}"
        found[start] = None if row[metric] is None else exact(row[metric])
    return dict(sorted(found.items()))
