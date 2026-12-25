"""Metrics computed a second time, in Python and without SQL: what the oracles of the packs share.

The formula and the fixtures of a pack metric come from the same hand, so a wrong idea can be in
both and every binding agrees with it. `retail_oracle.py` and `telco_oracle.py` are written from the
definitions of the problems (SPEC 15.4) and never read the metric's SQL: only its fixture inputs.

Values are exact fractions; a value is rounded once, after its aggregation, half away from zero.
A part of a ratio is rounded at the grain of the ratio, after its own aggregation.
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
    rows: Iterable[Row],
    time: str,
    grain: str,
    counts: Callable[[Row], bool],
    value: Callable[[Row], Fraction | None],
    decimals: int | None = None,
) -> Series:
    """Add a value per period over the rows that count. No such row, no period."""
    groups: dict[str, list[Fraction | None]] = {}
    for row in rows:
        if counts(row):
            groups.setdefault(period(row[time], grain), []).append(value(row))
    found: Series = {}
    for start, values in groups.items():
        known = [item for item in values if item is not None]
        if not known:
            found[start] = None
            continue
        added = sum(known, Fraction(0))
        found[start] = added if decimals is None else rounded(added, decimals)
    return found


def number(name: str) -> Callable[[Row], Fraction | None]:
    """A column as an exact number."""
    return lambda row: None if row.get(name) is None else exact(row[name])


def one(_: Row) -> Fraction:
    """Count the row."""
    return Fraction(1)


def divided(above: Series, below: Series, decimals: int, times: int = 1) -> Series:
    """One series over another, per period that one of them has."""
    found: Series = {}
    for start in above.keys() | below.keys():
        top, bottom = above.get(start), below.get(start)
        found[start] = (
            None if top is None or not bottom else rounded(top * times / bottom, decimals)
        )
    return found


def as_series(rows: Iterable[Row], time: str, metric: str) -> Series:
    """The `expected` rows of a fixture as period start -> value; a period may be there once."""
    found: Series = {}
    for row in rows:
        assert set(row) == {time, metric}, row
        start = str(row[time])
        assert start not in found, f"two rows for {start}"
        found[start] = None if row[metric] is None else exact(row[metric])
    return dict(sorted(found.items()))


def assert_expected(name: str, time: str, wanted: Series, data: Row, case: str) -> None:
    """The `expected` rows of a fixture are the second computation, within its own tolerance."""
    given = as_series(data["expected"], time, name)
    assert set(given) == set(wanted), f"{case}: other periods"
    tolerance = exact(data["tolerance"].get("abs", 0))
    for start, value in wanted.items():
        shown = given[start]
        if value is None or shown is None:
            assert shown == value, f"{case} {start}: {shown} instead of {value}"
        else:
            assert abs(shown - value) <= tolerance, (
                f"{case} {start}: {float(shown)} instead of {float(value)}"
            )
