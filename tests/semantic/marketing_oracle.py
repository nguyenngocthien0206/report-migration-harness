"""The metrics of `marketing` computed a second time, in Python and without SQL.

Written from the definitions of the problem (`marketing-pack`, SPEC 15.4, D-038), never from the
metric's SQL; `metric_oracle.py` says how values are added and rounded.

Money is in dong. An amount in dong keeps its value; any other is multiplied by the rate
`FIRST_DAY` of the first day of its month. A period with one amount that has no rate has no total at
all: null, never the sum of the others. An order belongs to a campaign when its last touch of a
campaign is at most `LOOKBACK` before it, in exact time and with both ends. A part of a ratio is
added over the period of the ratio and rounded there, before the division.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from fractions import Fraction
from typing import Any

from metric_oracle import Inputs, Row, Series, divided, exact, number, one, period, rounded, total

type Keep = Callable[[Row], bool]
type Rate = Callable[[Inputs, str, str], Fraction | None]
type Metric = Callable[[Inputs], Series]

SPEND, ORDERS, RATES = "ad_spend_daily", "conversions", "fx_rates"
TARGET, KIND = "VND", "FIRST_DAY"
LOOKBACK = dt.timedelta(days=7)
CENTS = 2


# --- money ----------------------------------------------------------------------------------------


def listed(inputs: Inputs, day: str, code: str, kind: str = KIND) -> Fraction | None:
    """The rate that the inputs list for a day, or None."""
    found = [
        exact(row["rate"])
        for row in inputs.get(RATES, [])
        if (str(row["rate_date"]), row["from_currency"], row["to_currency"], row["rate_type"])
        == (day, code, TARGET, kind)
    ]
    assert len(found) <= 1, f"two rates for {code} on {day}"
    return found[0] if found else None


def month_start(inputs: Inputs, day: str, code: str) -> Fraction | None:
    """The rule of the pack: the rate of the first day of the month of the amount."""
    return listed(inputs, period(day, "month"), code)


def money(
    inputs: Inputs,
    entity: str,
    time: str,
    column: str,
    grain: str = "day",
    keep: Keep = lambda _: True,
    rate: Rate = month_start,
    *,
    partial: bool = False,
    per_row: bool = False,
) -> Series:
    """Add converted amounts per period. `partial` and `per_row` are mistakes."""
    groups: dict[str, list[Fraction]] = {}
    unknown: set[str] = set()
    for row in inputs.get(entity, []):
        if not keep(row):
            continue
        start = period(row[time], grain)
        values = groups.setdefault(start, [])
        if row.get(column) is None:
            continue
        code = str(row["currency_code"])
        factor = Fraction(1) if code == TARGET else rate(inputs, str(row[time]), code)
        if factor is None:
            unknown.add(start)
        else:
            amount = exact(row[column]) * factor
            values.append(rounded(amount, CENTS) if per_row else amount)
    return {
        start: None
        if not values or (start in unknown and not partial)
        else rounded(sum(values, Fraction(0)), CENTS)
        for start, values in groups.items()
    }


# --- spend ----------------------------------------------------------------------------------------


def ad_spend(inputs: Inputs, grain: str = "day", **options: Any) -> Series:
    return money(inputs, SPEND, "spend_date", "spend_amount", grain, **options)


def counted(column: str) -> Metric:
    return lambda inputs: total(
        inputs.get(SPEND, []), "spend_date", "day", lambda _: True, number(column)
    )


impressions, clicks = counted("impressions"), counted("clicks")


def ctr(inputs: Inputs) -> Series:
    return divided(clicks(inputs), impressions(inputs), 4)


def cpc(inputs: Inputs) -> Series:
    return divided(ad_spend(inputs), clicks(inputs), CENTS)


def cpm(inputs: Inputs) -> Series:
    return divided(ad_spend(inputs), impressions(inputs), CENTS, 1000)


# --- orders ---------------------------------------------------------------------------------------


def moment(value: Any) -> dt.datetime:
    """A UTC timestamp of a fixture."""
    found = dt.datetime.fromisoformat(str(value))
    return (
        found.replace(tzinfo=None)
        if found.tzinfo is None
        else found.astimezone(dt.UTC).replace(tzinfo=None)
    )


def attributed(row: Row) -> bool:
    """The last touch of a campaign is at most the lookback before the order."""
    touch = row.get("last_campaign_touch_at")
    return touch is not None and moment(row["converted_at"]) - moment(touch) <= LOOKBACK


def is_new(row: Row) -> bool:
    """Unknown is not new."""
    return row.get("is_new_customer") is True


def orders(inputs: Inputs, grain: str = "day", keep: Keep = lambda _: True) -> Series:
    return total(inputs.get(ORDERS, []), "conversion_date", grain, keep, one)


def revenue(inputs: Inputs, grain: str = "day", **options: Any) -> Series:
    return money(inputs, ORDERS, "conversion_date", "revenue", grain, **options)


def conversions(inputs: Inputs) -> Series:
    return orders(inputs)


def conversion_revenue(inputs: Inputs) -> Series:
    return revenue(inputs)


def attributed_revenue(inputs: Inputs) -> Series:
    return revenue(inputs, keep=attributed)


def attributed_conversions(inputs: Inputs) -> Series:
    return orders(inputs, keep=attributed)


def new_customers(inputs: Inputs) -> Series:
    return orders(inputs, keep=is_new)


# --- by month: each part by its own date ----------------------------------------------------------


def cpa(inputs: Inputs) -> Series:
    return divided(ad_spend(inputs, "month"), orders(inputs, "month", attributed), CENTS)


def roas(inputs: Inputs) -> Series:
    return divided(revenue(inputs, "month", keep=attributed), ad_spend(inputs, "month"), 4)


def cac(inputs: Inputs) -> Series:
    return divided(ad_spend(inputs, "month"), orders(inputs, "month", is_new), CENTS)


METRICS: dict[str, Metric] = {
    "ad_spend": ad_spend,
    "impressions": impressions,
    "clicks": clicks,
    "ctr": ctr,
    "cpc": cpc,
    "cpm": cpm,
    "conversions": conversions,
    "conversion_revenue": conversion_revenue,
    "attributed_revenue": attributed_revenue,
    "attributed_conversions": attributed_conversions,
    "new_customers": new_customers,
    "cpa": cpa,
    "roas": roas,
    "cac": cac,
}


def expected_rows(metric: str, inputs: Inputs) -> Series:
    """The value of a metric per period start."""
    return dict(sorted(METRICS[metric](inputs).items()))


# --- plausible mistakes ---------------------------------------------------------------------------


def not_converted(_: Inputs, __: str, ___: str) -> Fraction:
    """Dollars and dong added as plain numbers."""
    return Fraction(1)


def last_known(inputs: Inputs, day: str, code: str) -> Fraction | None:
    """The newest rate up to the day, whatever its month: what a lookup without a rule does."""
    days = sorted(
        str(row["rate_date"])
        for row in inputs.get(RATES, [])
        if str(row["rate_date"]) <= day
        and (row["from_currency"], row["to_currency"], row["rate_type"]) == (code, TARGET, KIND)
    )
    return listed(inputs, days[-1], code) if days else None


def month_before(inputs: Inputs, day: str, code: str) -> Fraction | None:
    """The rate of the previous month, or that of the month where there is none."""
    first = dt.date.fromisoformat(period(day, "month"))
    previous = (first - dt.timedelta(days=1)).replace(day=1).isoformat()
    return listed(inputs, previous, code) or month_start(inputs, day, code)


def within(row: Row, days: int, *, dates: bool = False, end: bool = True) -> bool:
    """Another lookback: other days, whole dates, or without its end."""
    touch = row.get("last_campaign_touch_at")
    if touch is None:
        return False
    if dates:
        gap = moment(row["converted_at"]).date() - moment(touch).date()
    else:
        gap = moment(row["converted_at"]) - moment(touch)
    return gap < dt.timedelta(days=days) or (end and gap == dt.timedelta(days=days))


LOOKBACKS: dict[str, Keep] = {
    "whatever the age of the touch": lambda row: row.get("last_campaign_touch_at") is not None,
    "a lookback of 30 days": lambda row: within(row, 30),
    "a lookback by dates": lambda row: within(row, 7, dates=True),
    "a lookback without its end": lambda row: within(row, 7, end=False),
}


def by_utc_day(inputs: Inputs) -> Inputs:
    """The day of the UTC timestamp instead of the local business day."""
    rows = [
        {**row, "conversion_date": moment(row["converted_at"]).date().isoformat()}
        for row in inputs.get(ORDERS, [])
    ]
    return {**inputs, ORDERS: rows}


def average_of_campaigns(metric: str, decimals: int) -> Metric:
    """The mean of the value of each row, where the value of the totals is asked."""

    def compute(inputs: Inputs) -> Series:
        found: dict[str, list[Fraction]] = {}
        for row in inputs.get(SPEND, []):
            for start, value in METRICS[metric]({**inputs, SPEND: [row]}).items():
                if value is not None:
                    found.setdefault(start, []).append(value)
        return {
            start: rounded(sum(values, Fraction(0)) / len(values), decimals)
            for start, values in found.items()
        }

    return compute


def over(above: Metric, below: Metric, decimals: int, times: int = 1) -> Metric:
    return lambda inputs: divided(above(inputs), below(inputs), decimals, times)


def monthly_spend(**options: Any) -> Metric:
    return lambda inputs: ad_spend(inputs, "month", **options)


def monthly_revenue(**options: Any) -> Metric:
    return lambda inputs: revenue(inputs, "month", **options)


def monthly_orders(keep: Keep = lambda _: True) -> Metric:
    return lambda inputs: orders(inputs, "month", keep)


# (metric, name of the mistake) -> the wrong computation. A fixture of the metric must show it.
MISTAKES: dict[tuple[str, str], Metric] = {
    ("ad_spend", "plain numbers"): lambda i: ad_spend(i, rate=not_converted),
    ("ad_spend", "the rate of the month before"): lambda i: ad_spend(i, rate=month_before),
    ("ad_spend", "the last known rate"): lambda i: ad_spend(i, rate=last_known),
    ("ad_spend", "without what has no rate"): lambda i: ad_spend(i, partial=True),
    ("ad_spend", "each row rounded"): lambda i: ad_spend(i, per_row=True),
    ("conversion_revenue", "plain numbers"): lambda i: revenue(i, rate=not_converted),
    ("conversion_revenue", "the rate of the month before"): lambda i: revenue(i, rate=month_before),
    ("conversion_revenue", "without what has no rate"): lambda i: revenue(i, partial=True),
    ("conversion_revenue", "attributed orders only"): attributed_revenue,
    ("conversion_revenue", "by UTC day"): lambda i: revenue(by_utc_day(i)),
    ("attributed_revenue", "every order"): conversion_revenue,
    ("attributed_revenue", "plain numbers"): lambda i: revenue(
        i, keep=attributed, rate=not_converted
    ),
    ("attributed_revenue", "without what has no rate"): lambda i: revenue(
        i, keep=attributed, partial=True
    ),
    ("attributed_revenue", "by UTC day"): lambda i: attributed_revenue(by_utc_day(i)),
    **{
        ("attributed_revenue", name): (lambda i, keep=keep: revenue(i, keep=keep))
        for name, keep in LOOKBACKS.items()
    },
    ("attributed_conversions", "every order"): conversions,
    **{
        ("attributed_conversions", name): (lambda i, keep=keep: orders(i, keep=keep))
        for name, keep in LOOKBACKS.items()
    },
    ("conversions", "attributed orders only"): attributed_conversions,
    ("conversions", "by UTC day"): lambda i: conversions(by_utc_day(i)),
    ("new_customers", "every order"): conversions,
    ("new_customers", "unknown counts as new"): lambda i: orders(
        i, keep=lambda row: row.get("is_new_customer") is not False
    ),
    ("new_customers", "by UTC day"): lambda i: new_customers(by_utc_day(i)),
    ("ctr", "the average of the campaigns"): average_of_campaigns("ctr", 4),
    ("cpc", "the average of the campaigns"): average_of_campaigns("cpc", CENTS),
    ("cpm", "the average of the campaigns"): average_of_campaigns("cpm", CENTS),
    ("cpc", "plain numbers"): over(lambda i: ad_spend(i, rate=not_converted), clicks, CENTS),
    ("cpm", "plain numbers"): over(
        lambda i: ad_spend(i, rate=not_converted), impressions, CENTS, 1000
    ),
    ("cpm", "per impression"): over(ad_spend, impressions, CENTS),
    ("cpa", "over every order"): over(monthly_spend(), monthly_orders(), CENTS),
    ("cpa", "over new customers"): cac,
    ("cpa", "without what has no rate"): over(
        monthly_spend(partial=True), monthly_orders(attributed), CENTS
    ),
    ("cac", "over every order"): over(monthly_spend(), monthly_orders(), CENTS),
    ("cac", "over attributed orders"): cpa,
    ("roas", "revenue of every order"): over(monthly_revenue(), monthly_spend(), 4),
    ("roas", "spend in dollars"): over(
        monthly_revenue(keep=attributed), monthly_spend(rate=not_converted), 4
    ),
    ("roas", "without what has no rate"): over(
        monthly_revenue(keep=attributed), monthly_spend(partial=True), 4
    ),
}
