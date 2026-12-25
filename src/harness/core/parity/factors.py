"""One factor behind every difference of a column, such as the rate of another month (Q-126).

The values are rounded, so each pair allows a small range of factors. The ranges of a column have to
share one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from fractions import Fraction

FACTOR_VALUES = 3  # so many different values of a column show that the factor is no accident
EXACT = Decimal("0.001")  # and they have enough digits to tell it within 0.1 %
SMALL = 5  # rows that a join repeats or a filter drops give factors such as 2, 3/2 or 2/3

type Pair = tuple[Decimal, Decimal]


def one_factor(columns: Mapping[str, Sequence[Pair]]) -> tuple[str, Decimal] | None:
    """The column with the most exact factor and the factor, or None when some column has none.

    `columns` holds the legacy and the target value of every difference. Each column has a factor of
    its own, because a ratio to a converted amount moves the other way. A fraction of
    small numbers is no rate: rows that are there twice or not at all give it.
    """
    found = []
    for column, pairs in sorted(columns.items()):
        bounds = factor_bounds(pairs)
        if bounds is None or bounds[0] <= 1 <= bounds[1] or _of_rows(*bounds):
            return None
        found.append((bounds[1] - bounds[0], column, (bounds[0] + bounds[1]) / 2))
    width, column, factor = min(found)
    if width > EXACT * factor or len({a for a, _ in columns[column]}) < FACTOR_VALUES:
        return None
    return column, factor


def factor_bounds(pairs: Sequence[Pair]) -> tuple[Decimal, Decimal] | None:
    """The lowest and highest factor that explain every pair, when both sides are rounded."""
    slack = [_half_unit([pair[side] for pair in pairs]) for side in (0, 1)]
    low, high = Decimal(0), Decimal("Infinity")
    for a, b in pairs:
        if (a > 0) != (b > 0) or abs(a) <= slack[0] or abs(b) <= slack[1]:
            return None
        low = max(low, (abs(b) - slack[1]) / (abs(a) + slack[0]))
        high = min(high, (abs(b) + slack[1]) / (abs(a) - slack[0]))
    return (low, high) if low <= high else None


def _half_unit(values: Sequence[Decimal]) -> Decimal:
    """Half of the last decimal place that a column shows."""
    exponents = [value.as_tuple().exponent for value in values]
    return Decimal(1).scaleb(min(0, *(e for e in exponents if isinstance(e, int)))) / 2


def _of_rows(low: Decimal, high: Decimal) -> bool:
    """True for a factor such as 2, 3/2 or 1/7, which repeated or dropped rows give."""
    if high < 1:  # the same test for n and for 1/n
        low, high = 1 / high, 1 / low
    near = Fraction((low + high) / 2).limit_denominator(SMALL)
    simple = near.numerator <= SMALL or near.denominator == 1
    return simple and Fraction(low) <= near <= Fraction(high)
