"""Synthetic metrics that convert money (`currency.convert`, D-038), computed by hand.

Every fixture says how a plausible wrong implementation differs: a rate of another day, type or
direction, a rate row that doubles an amount, a sum that leaves out what it cannot convert, a
rounding before the sum. The rows and the entities are in `currency_rows.py`.
"""

from __future__ import annotations

from currency_rows import (
    BY_DAY,
    BY_MONTH,
    CENTS,
    FEB,
    JAN,
    JUL,
    NOISE,
    PERIOD,
    USUAL,
    Definition,
    fee,
    fees,
    of,
    paid,
    payments,
    rate,
)
from semantic_support import metric

METRICS: dict[str, Definition] = {
    "paid_vnd": of(
        payments("paid_vnd", BY_MONTH, rounding=CENTS),
        two_currencies_in_one_period=(
            "5 January: 100 * 25000 + 50000 = 2550000; adding the plain numbers gives 50100. "
            "6 January: 2 * 25000.",
            {"2026-01-05": 2550000, "2026-01-06": 50000},
            {
                "payments": [
                    paid("2026-01-05", 100),
                    paid("2026-01-05", 50000, "VND"),
                    paid("2026-01-05", 1, cancelled=True),
                    paid("2026-01-06", 2),
                ]
            },
        ),
        the_rate_of_the_month_of_the_amount=(
            "31 January takes the rate of 1 January, 1 and 28 February that of 1 February.",
            {"2026-01-31": 25000, "2026-02-01": 26000, "2026-02-28": 52000},
            {"payments": [paid("2026-01-31", 1), paid(FEB, 1), paid("2026-02-28", 2)]},
        ),
        a_missing_rate_gives_null=(
            "5 January: 7 euros have no rate, so the day has no total; leaving them out gives "
            "25010. 6 January is complete. 7 January has only euros: a row with null.",
            {"2026-01-05": None, "2026-01-06": 25000, "2026-01-07": None},
            {
                "payments": [
                    paid("2026-01-05", 1),
                    paid("2026-01-05", 7, "EUR"),
                    paid("2026-01-05", 10, "VND"),
                    paid("2026-01-06", 1),
                    paid("2026-01-07", 3, "EUR"),
                ]
            },
        ),
        what_does_not_count_needs_no_rate=(
            "5 January: the cancelled euros and the euros without an amount need no rate: 25000. "
            "6 January has only a cancelled payment: no row.",
            {"2026-01-05": 25000},
            {
                "payments": [
                    paid("2026-01-05", 1),
                    paid("2026-01-05", 7, "EUR", cancelled=True),
                    paid("2026-01-05", None, "EUR"),
                    paid("2026-01-06", 7, "EUR", cancelled=True),
                ]
            },
        ),
        other_rates_do_not_replace_a_missing_one=(
            "There is a closing rate, a rate to euros, the way back, a rate of the euro, one of "
            "5 January and older ones, but none of 1 January. The dong of 6 January need none.",
            {"2026-01-05": None, "2026-01-06": 10},
            {
                "payments": [paid("2026-01-05", 1), paid("2026-01-06", 10, "VND")],
                "rates": NOISE,
            },
        ),
        other_rates_do_not_count_an_amount_again=(
            "The same rows next to the right one: 1 * 25000, once.",
            {"2026-01-05": 25000, "2026-01-06": 10},
            {
                "payments": [paid("2026-01-05", 1), paid("2026-01-06", 10, "VND")],
                "rates": [*NOISE, *USUAL],
            },
        ),
        the_target_currency_needs_no_rate=(
            "Dong stay as they are, without any rate.",
            {"2026-01-05": 30, "2026-02-05": 5},
            {
                "payments": [
                    paid("2026-01-05", 10, "VND"),
                    paid("2026-01-05", 20, "VND"),
                    paid("2026-02-05", 5, "VND"),
                ],
                "rates": None,
            },
        ),
        the_target_currency_keeps_its_value=(
            "A row that says 2 dong for one dong changes nothing: 10.",
            {"2026-01-05": 10},
            {
                "payments": [paid("2026-01-05", 10, "VND")],
                "rates": [rate(JAN, 2, source="VND")],
            },
        ),
        rounded_after_the_sum=(
            "3 * 0.01 * 0.333 = 0.00999, rounded 0.01. Rounding each amount gives 0.",
            {"2026-01-05": 0.01},
            {"payments": [paid("2026-01-05", 0.01)] * 3, "rates": [rate(JAN, 0.333)]},
        ),
        amounts_that_cancel_out=(
            "25000 - 1 * 25000 = 0: a day with payments has a row.",
            {"2026-01-05": 0},
            {"payments": [paid("2026-01-05", 25000, "VND"), paid("2026-01-05", -1)]},
        ),
        no_rows=("No payment, no row.", {}, {"payments": []}),
    ),
    "paid_vnd_by_day_rate": of(
        payments("paid_vnd_by_day_rate", BY_DAY),
        the_rate_of_the_day_itself=(
            "1, 5 and 6 January each have a rate. 7 January has none: neither the last known one "
            "nor that of the month's first day replaces it. The dong of 8 January need none.",
            {
                "2026-01-01": 25000,
                "2026-01-05": 25100,
                "2026-01-06": 50400,
                "2026-01-07": None,
                "2026-01-08": 3,
            },
            {
                "payments": [
                    paid(JAN, 1),
                    paid("2026-01-05", 1),
                    paid("2026-01-06", 2),
                    paid("2026-01-07", 1),
                    paid("2026-01-08", 3, "VND"),
                ],
                "rates": [
                    rate(JAN, 25000),
                    rate("2026-01-05", 25100),
                    rate("2026-01-06", 25200),
                ],
            },
        ),
    ),
    # A timestamp as the time dimension, by month.
    "month_paid_vnd": of(
        payments("month_paid_vnd", BY_MONTH, grain="month", time_dimension="paid_at"),
        the_last_second_of_a_month=(
            "31 January 23:59:59 takes the rate of January, midnight that of February.",
            {JAN: 50000, FEB: 26000},
            {
                "payments": [
                    paid("2026-01-31", 2, at="23:59:59"),
                    paid(FEB, 1, at="00:00:00"),
                ]
            },
        ),
        one_missing_rate_empties_the_month=(
            "The euros of 20 January have no rate, so January has no total. February has one.",
            {JAN: None, FEB: 26000},
            {"payments": [paid("2026-01-05", 1), paid("2026-01-20", 1, "EUR"), paid(FEB, 1)]},
        ),
    ),
    "month_paid_vnd_by_day_rate": of(
        payments("month_paid_vnd_by_day_rate", BY_DAY, grain="month", time_dimension="paid_at"),
        every_amount_by_its_own_day=(
            "25100 + 25200 = 50300, not twice the rate of 1 January.",
            {JAN: 50300},
            {
                "payments": [
                    paid("2026-01-05", 1, at="10:30:00"),
                    paid("2026-01-06", 1, at="23:59:59"),
                ],
                "rates": [
                    rate(JAN, 25000),
                    rate("2026-01-05", 25100),
                    rate("2026-01-06", 25200),
                ],
            },
        ),
    ),
    "largest_payment_vnd": of(
        payments("largest_payment_vnd", BY_MONTH, measure={"agg": "max", "expr": "amount"}),
        compared_in_one_currency=(
            "5 January: 1 dollar is 25000 dong, more than 20000. 6 January: nobody knows whether "
            "a euro is more than 20000 dong: null.",
            {"2026-01-05": 25000, "2026-01-06": None},
            {
                "payments": [
                    paid("2026-01-05", 1),
                    paid("2026-01-05", 20000, "VND"),
                    paid("2026-01-06", 1, "EUR"),
                    paid("2026-01-06", 20000, "VND"),
                ]
            },
        ),
    ),
    "fees_vnd": of(
        fees("fees_vnd", "amount"),
        a_constant_currency=(
            "Every fee is in dollars: (2 + 1) * 25000, and March has no rate.",
            {"2026-01-05": 75000, "2026-03-05": None},
            {"fees": [fee("2026-01-05", 2), fee("2026-01-05", 1), fee("2026-03-05", 1)]},
        ),
    ),
    "commission_vnd": of(
        fees("commission_vnd", "amount * rate"),
        a_column_with_the_name_of_the_rate=(
            "The fee's own `rate` is a share: 100 * 0.02 = 2 dollars, 50000 dong.",
            {"2026-01-05": 50000},
            {"fees": [fee("2026-01-05", 100, 0.02)]},
        ),
    ),
    "payments_count": of(
        payments("payments_count", None, measure={"agg": "count", "expr": "payment_id"}),
    ),
    "vnd_per_payment": of(
        metric(
            "vnd_per_payment",
            "ratio",
            numerator="paid_vnd",
            denominator="payments_count",
            time_dimension="paid_on",
            unit="currency",
        ),
        one_part_converts_and_the_other_does_not=(
            "5 January: (25000 + 5000) / 2 = 15000. 6 January: no rate of the euro: null.",
            {"2026-01-05": 15000, "2026-01-06": None},
            {
                "payments": [
                    paid("2026-01-05", 1),
                    paid("2026-01-05", 5000, "VND"),
                    paid("2026-01-06", 1, "EUR"),
                    paid("2026-01-06", 5000, "VND"),
                ],
                "rates": [*USUAL, *NOISE[:3]],
            },
        ),
    ),
    # Coarser than its parts, which have other time columns and the same rates.
    "fee_share": of(
        metric(
            "fee_share",
            "ratio",
            numerator="fees_vnd",
            denominator="paid_vnd",
            grain="quarter",
            time_dimension=PERIOD,
            unit="ratio",
            rounding={"decimals": 4, "apply": "after_aggregation"},
        ),
        each_month_at_its_own_rate=(
            "Fees 25000 + 26000 = 51000, paid 10 * 25000 + 260000 = 510000: 0.1. The rate of the "
            "quarter's first day for both fees gives 0.098.",
            {JAN: 0.1},
            {
                "fees": [fee("2026-01-05", 1), fee("2026-02-05", 1)],
                "payments": [paid("2026-01-20", 10), paid("2026-02-20", 260000, "VND")],
            },
        ),
        a_missing_rate_on_either_side=(
            "First quarter: the euros paid have no rate. Second: the fee has none. Third: "
            "27000 / 270000.",
            {JAN: None, "2026-04-01": None, JUL: 0.1},
            {
                "fees": [fee("2026-01-05", 1), fee("2026-04-05", 1), fee("2026-07-05", 1)],
                "payments": [
                    paid("2026-01-05", 10),
                    paid("2026-03-05", 1, "EUR"),
                    paid("2026-04-05", 250000, "VND"),
                    paid("2026-07-05", 270000, "VND"),
                ],
                "rates": [*USUAL, rate(JUL, 27000)],
            },
        ),
    ),
    "net_vnd": of(
        metric(
            "net_vnd",
            "derived",
            expression="paid_vnd - fees_vnd",
            time_dimension=PERIOD,
            unit="currency",
        ),
        both_converted=(
            "5 January: 10 * 25000 - 25000. 6 January: the euros have no rate: null.",
            {"2026-01-05": 225000, "2026-01-06": None},
            {
                "payments": [paid("2026-01-05", 10), paid("2026-01-06", 1, "EUR")],
                "fees": [fee("2026-01-05", 1), fee("2026-01-06", 1)],
            },
        ),
    ),
    # The same amounts by two rules at once.
    "rate_gain": of(
        metric(
            "rate_gain",
            "derived",
            expression="paid_vnd_by_day_rate - paid_vnd",
            time_dimension="paid_on",
            unit="currency",
        ),
        two_rules_over_the_same_rows=(
            "2 * 25100 - 2 * 25000 = 200.",
            {"2026-01-05": 200},
            {
                "payments": [paid("2026-01-05", 2)],
                "rates": [rate(JAN, 25000), rate("2026-01-05", 25100)],
            },
        ),
    ),
    "running_vnd": of(
        payments("running_vnd", BY_MONTH, kind="cumulative"),
        across_two_months=(
            "25000, then + 5000, then + 26000 by the rate of February.",
            {"2026-01-30": 25000, "2026-01-31": 30000, FEB: 56000},
            {
                "payments": [
                    paid("2026-01-30", 1),
                    paid("2026-01-31", 5000, "VND"),
                    paid(FEB, 1),
                ]
            },
        ),
        unknown_from_the_first_missing_rate_on=(
            "From 6 January on every total holds euros that nobody can convert.",
            {"2026-01-05": 25000, "2026-01-06": None, "2026-01-07": None},
            {
                "payments": [
                    paid("2026-01-05", 1),
                    paid("2026-01-06", 1, "EUR"),
                    paid("2026-01-07", 9, "VND"),
                ]
            },
        ),
    ),
    "running_3d_vnd": of(
        payments("running_3d_vnd", BY_MONTH, kind="cumulative", window={"value": 3, "unit": "day"}),
        known_again_after_the_window=(
            "The euros of 5 January are in the windows of 5, 6 and 7 January. On 8 January the "
            "window starts on the 6th: 10 + 20 + 1 * 25000.",
            {"2026-01-05": None, "2026-01-06": None, "2026-01-07": None, "2026-01-08": 25030},
            {
                "payments": [
                    paid("2026-01-05", 1, "EUR"),
                    paid("2026-01-06", 10, "VND"),
                    paid("2026-01-07", 20, "VND"),
                    paid("2026-01-08", 1),
                ]
            },
        ),
    ),
    "recent_vnd": of(
        payments(
            "recent_vnd",
            BY_MONTH,
            filters=["touched_at >= timestamp_add('day', -:lookback_days, paid_at)"],
            parameters={"lookback_days": {"type": "integer", "default": 7}},
        ),
        to_the_minute=(
            "Paid on 15 January at 09:00. A touch 7 days before counts (1 dollar), one a minute "
            "earlier does not (10), one later that day does (100), and no touch does not (1000): "
            "101 * 25000. By dates alone it is 111. The euros that are out need no rate.",
            {"2026-01-15": 2525000},
            {
                "payments": [
                    paid("2026-01-15", 1, at="09:00:00", touched="2026-01-08T09:00:00"),
                    paid("2026-01-15", 10, at="09:00:00", touched="2026-01-08T08:59:00"),
                    paid("2026-01-15", 100, at="09:00:00", touched="2026-01-08T23:59:00"),
                    paid("2026-01-15", 1000, at="09:00:00"),
                    paid("2026-01-15", 5, "EUR", at="09:00:00", touched="2026-01-08T08:59:59"),
                    paid("2026-01-16", 1, at="09:00:00", touched="2026-01-09T08:59:59"),
                ]
            },
        ),
    ),
    # No conversion at all: the filter alone compares two timestamps of one day.
    "touched_before": of(
        payments(
            "touched_before",
            None,
            measure={"agg": "count", "expr": "payment_id"},
            filters=["touched_at <= paid_at"],
        ),
        two_times_of_one_day=(
            "08:59 and 09:00 are at or before 09:00, 09:01 is not: 2. By dates alone it is 3.",
            {"2026-01-15": 2},
            {
                "payments": [
                    paid("2026-01-15", 1, at="09:00:00", touched="2026-01-15T08:59:00"),
                    paid("2026-01-15", 1, at="09:00:00", touched="2026-01-15T09:00:00"),
                    paid("2026-01-15", 1, at="09:00:00", touched="2026-01-15T09:01:00"),
                ],
                "rates": None,
            },
        ),
    ),
}

CONVERTING = sorted(name for name, (data, _) in METRICS.items() if data.get("currency"))
