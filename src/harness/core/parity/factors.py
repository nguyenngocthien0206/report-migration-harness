"""One factor behind every difference of a column, such as the rate of another month (Q-126).

The values are rounded, so each pair allows a small range of factors. The ranges of a column have to
share one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

FACTOR_VALUES = 3  # so many values of one column show that the factor is no accident

type Pair = tuple[Decimal, Decimal]


def one_factor(columns: Mapping[str, Sequence[Pair]]) -> tuple[str, Decimal] | None:
    """The column with the most exact factor and the factor, or None when some column has none.

    `columns` holds the legacy and the target value of every difference. Each column has a factor of
    its own, because a ratio to a converted amount moves the other way. A whole number of times is
    no rate: a join that doubles the rows gives it.
    """
    found = []
    for column, pairs in sorted(columns.items()):
        bounds = factor_bounds(pairs)
        if bounds is None or bounds[0] <= 1 <= bounds[1] or _whole(*bounds):
            return None
        found.append((bounds[1] - bounds[0], column, (bounds[0] + bounds[1]) / 2))
    if not any(len(pairs) >= FACTOR_VALUES for pairs in columns.values()):
        return None
    _, column, factor = min(found)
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


def _whole(low: Decimal, high: Decimal) -> bool:
    middle = (low + high) / 2
    times = max(middle, 1 / middle).to_integral_value()
    return low <= times <= high or low <= 1 / times <= high
