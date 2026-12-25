"""The metrics of `telco` computed a second time, in Python and without SQL.

Written from the definitions of the problem (`telco-pack`, SPEC 15.4), never from the metric's SQL;
`metric_oracle.py` says how values are added and rounded.

A month of `subscriber_status_history` has one row per subscriber with three facts: active on the
last day of the month before, at the end of the first day, and at the end of the last day. Counts
over it add up 0 and 1, so a month in which nobody qualifies has 0 and not a missing row.
`usage_daily` has a row only for a day with usage, and test SIMs count in none of its metrics. An
average per user divides by the actives of an average calendar day: the subscriber days of the month
over all its days, also those on which nobody used anything.
"""

from __future__ import annotations

import calendar
import datetime as dt
from collections.abc import Callable, Mapping
from fractions import Fraction
from typing import Any

from metric_oracle import Inputs, Row, Series, divided, number, one, total

type Fact = Callable[[Row], bool]

HISTORY, USAGE, RECHARGES = "subscriber_status_history", "usage_daily", "recharges"


# --- subscribers ----------------------------------------------------------------------------------


def at_previous_end(row: Row) -> bool:
    return row["is_active_at_previous_end"] is True


def at_start(row: Row) -> bool:
    return row["is_active_at_start"] is True


def at_end(row: Row) -> bool:
    return row["is_active_at_end"] is True


def signed(row: Row, plus: Fact, minus: Fact) -> Fraction:
    return Fraction(int(plus(row)) - int(minus(row)))


def people(inputs: Inputs, value: Callable[[Row], Fraction | None]) -> Series:
    """Add a value over every subscriber of a month. There is no filter."""
    return total(inputs.get(HISTORY, []), "month_start", "month", lambda _: True, value)


def counted(inputs: Inputs, fact: Fact) -> Series:
    return people(inputs, lambda row: Fraction(int(fact(row))))


def active_subscribers(inputs: Inputs) -> Series:
    return counted(inputs, at_end)


def opening_active_subscribers(inputs: Inputs) -> Series:
    return counted(inputs, at_start)


def churned_subscribers(inputs: Inputs) -> Series:
    """Of those who were active on the first day. Who joined later and left is no churn."""
    return counted(inputs, lambda row: at_start(row) and not at_end(row))


def prepaid_active_subscribers(inputs: Inputs) -> Series:
    return counted(inputs, lambda row: at_end(row) and row["subscription_type"] == "PREPAID")


def net_adds(inputs: Inputs) -> Series:
    """From month end to month end, so the first day of the month is inside."""
    return people(inputs, lambda row: signed(row, at_end, at_previous_end))


def churn_rate(inputs: Inputs) -> Series:
    return divided(churned_subscribers(inputs), opening_active_subscribers(inputs), 4)


def prepaid_postpaid_mix(inputs: Inputs) -> Series:
    """The share of prepaid."""
    return divided(prepaid_active_subscribers(inputs), active_subscribers(inputs), 4)


# --- recharges ------------------------------------------------------------------------------------


def recharge_amount(inputs: Inputs) -> Series:
    rows = inputs.get(RECHARGES, [])
    return total(rows, "recharge_date", "day", lambda _: True, number("amount"), 2)


def recharge_count(inputs: Inputs) -> Series:
    return total(inputs.get(RECHARGES, []), "recharge_date", "day", lambda _: True, one)


# --- usage ----------------------------------------------------------------------------------------


def of_a_customer(row: Row) -> bool:
    return row["is_test_sim"] is False


def used(
    inputs: Inputs,
    grain: str,
    value: Callable[[Row], Fraction | None],
    decimals: int | None = None,
    counts: Fact = of_a_customer,
) -> Series:
    return total(inputs.get(USAGE, []), "usage_date", grain, counts, value, decimals)


def usage_revenue(inputs: Inputs, grain: str = "day") -> Series:
    return used(inputs, grain, number("charge_amount"), 2)


def total_voice_minutes(inputs: Inputs, grain: str = "day") -> Series:
    return used(inputs, grain, number("voice_minutes"))


def total_data_mb(inputs: Inputs, grain: str = "day") -> Series:
    return used(inputs, grain, number("data_mb"))


def active_subscriber_days(inputs: Inputs, grain: str = "day") -> Series:
    return used(inputs, grain, one)


def calendar_days_in_month(inputs: Inputs) -> Series:
    """All days of every month that has usage of a customer."""
    found: Series = {}
    for start in active_subscriber_days(inputs, "month"):
        first = dt.date.fromisoformat(start)
        found[start] = Fraction(calendar.monthrange(first.year, first.month)[1])
    return found


def average_daily_active_subscribers(inputs: Inputs) -> Series:
    return divided(active_subscriber_days(inputs, "month"), calendar_days_in_month(inputs), 4)


def per_average_user(amounts: Series, inputs: Inputs) -> Series:
    """An amount of a month over its average daily actives, which are not rounded before."""
    days, active = calendar_days_in_month(inputs), active_subscriber_days(inputs, "month")
    found: Series = {}
    for start, amount in amounts.items():
        one_month = divided({start: amount}, {start: active[start]}, 2, int(days[start] or 0))
        found |= one_month
    return found


def arpu(inputs: Inputs) -> Series:
    return per_average_user(usage_revenue(inputs, "month"), inputs)


def mou(inputs: Inputs) -> Series:
    return per_average_user(total_voice_minutes(inputs, "month"), inputs)


def data_usage_per_subscriber(inputs: Inputs) -> Series:
    return per_average_user(total_data_mb(inputs, "month"), inputs)


METRICS: dict[str, Callable[[Inputs], Series]] = {
    item.__name__: item
    for item in (
        active_subscribers,
        active_subscriber_days,
        arpu,
        average_daily_active_subscribers,
        calendar_days_in_month,
        churn_rate,
        churned_subscribers,
        data_usage_per_subscriber,
        mou,
        net_adds,
        opening_active_subscribers,
        prepaid_active_subscribers,
        prepaid_postpaid_mix,
        recharge_amount,
        recharge_count,
        total_data_mb,
        total_voice_minutes,
        usage_revenue,
    )
}


def expected_rows(metric: str, inputs: Inputs) -> Series:
    """The value of a metric per period start."""
    return dict(sorted(METRICS[metric](inputs).items()))


# --- plausible mistakes ---------------------------------------------------------------------------


def changed(inputs: Inputs, entity: str, change: Callable[[Row], Mapping[str, Any]]) -> Inputs:
    """The inputs with other values in the rows of one entity."""
    return {**inputs, entity: [{**row, **change(row)} for row in inputs.get(entity, [])]}


def with_test_sims(inputs: Inputs) -> Inputs:
    return changed(inputs, USAGE, lambda _: {"is_test_sim": False})


def base_at_the_end_before(inputs: Inputs) -> Inputs:
    """The opening base taken from the last day of the month before."""
    return changed(
        inputs, HISTORY, lambda row: {"is_active_at_start": row["is_active_at_previous_end"]}
    )


def everybody_at_the_start(inputs: Inputs) -> Inputs:
    return changed(inputs, HISTORY, lambda _: {"is_active_at_start": True})


def adds_since_the_first_day(inputs: Inputs) -> Inputs:
    return changed(
        inputs, HISTORY, lambda row: {"is_active_at_previous_end": row["is_active_at_start"]}
    )


def churn_by_reason(inputs: Inputs) -> Series:
    """Who has a reason, active on the first day or not. Silence for 90 days gives no reason."""
    return counted(inputs, lambda row: row.get("churn_reason") is not None)


def churn_over_the_end(inputs: Inputs) -> Series:
    return divided(churned_subscribers(inputs), active_subscribers(inputs), 4)


def share_of_the_opening_base(inputs: Inputs) -> Series:
    return divided(prepaid_active_subscribers(inputs), opening_active_subscribers(inputs), 4)


def days_with_usage(inputs: Inputs) -> Series:
    """The days on which somebody used something, instead of all days of the month."""
    days: dict[str, set[str]] = {}
    for row in inputs.get(USAGE, []):
        if of_a_customer(row):
            days.setdefault(str(row["usage_date"])[:7] + "-01", set()).add(str(row["usage_date"]))
    return {start: Fraction(len(found)) for start, found in days.items()}


def average_over_days_with_usage(inputs: Inputs) -> Series:
    return divided(active_subscriber_days(inputs, "month"), days_with_usage(inputs), 4)


def users_of_the_month(inputs: Inputs) -> Series:
    """Everybody seen in the month: the usual denominator, but not that of this operator."""
    users: dict[str, set[Any]] = {}
    for row in inputs.get(USAGE, []):
        if of_a_customer(row):
            users.setdefault(str(row["usage_date"])[:7] + "-01", set()).add(row["subscriber_id"])
    return {start: Fraction(len(found)) for start, found in users.items()}


def over_monthly_users(part: Callable[[Inputs, str], Series]) -> Callable[[Inputs], Series]:
    return lambda inputs: divided(part(inputs, "month"), users_of_the_month(inputs), 2)


def by_utc_day(inputs: Inputs) -> Inputs:
    """The day of the UTC timestamp instead of the local business day."""
    return changed(inputs, RECHARGES, lambda row: {"recharge_date": str(row["recharged_at"])[:10]})


def with_inputs(metric: str, change: Callable[[Inputs], Inputs]) -> Callable[[Inputs], Series]:
    """The right formula over wrong inputs."""
    return lambda inputs: METRICS[metric](change(inputs))


# (metric, name of the mistake) -> the wrong computation. A fixture of the metric must show it.
MISTAKES: dict[tuple[str, str], Callable[[Inputs], Series]] = {
    **{
        (name, "test SIMs count"): with_inputs(name, with_test_sims)
        for name in (
            "active_subscriber_days",
            "arpu",
            "average_daily_active_subscribers",
            "data_usage_per_subscriber",
            "mou",
            "total_data_mb",
            "total_voice_minutes",
            "usage_revenue",
        )
    },
    ("recharge_amount", "by UTC day"): with_inputs("recharge_amount", by_utc_day),
    ("recharge_count", "by UTC day"): with_inputs("recharge_count", by_utc_day),
    ("active_subscribers", "active at the start"): opening_active_subscribers,
    ("opening_active_subscribers", "active at the end before"): with_inputs(
        "opening_active_subscribers", base_at_the_end_before
    ),
    ("churned_subscribers", "whoever has a reason"): churn_by_reason,
    ("churned_subscribers", "whoever is not active at the end"): with_inputs(
        "churned_subscribers", everybody_at_the_start
    ),
    ("net_adds", "since the first day"): with_inputs("net_adds", adds_since_the_first_day),
    ("churn_rate", "over the actives at the end"): churn_over_the_end,
    ("prepaid_active_subscribers", "postpaid as well"): active_subscribers,
    ("prepaid_postpaid_mix", "over the opening base"): share_of_the_opening_base,
    ("average_daily_active_subscribers", "days with usage"): average_over_days_with_usage,
    ("average_daily_active_subscribers", "everybody of the month"): users_of_the_month,
    ("calendar_days_in_month", "days with usage"): days_with_usage,
    ("arpu", "over everybody of the month"): over_monthly_users(usage_revenue),
    ("mou", "over everybody of the month"): over_monthly_users(total_voice_minutes),
    ("data_usage_per_subscriber", "over everybody of the month"): over_monthly_users(total_data_mb),
}
