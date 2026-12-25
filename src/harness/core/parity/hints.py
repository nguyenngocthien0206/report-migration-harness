"""Which business rule a parity failure points to, by the categories of SPEC Appendix D.

The categories are tried in the order of the playbook and the first that fits wins. How each one
is recognized is the harness's reading (Q-083): SPEC names the order, not the tests.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from harness.core.parity.factors import one_factor

MASK = "***"
# Detection order, most specific pattern first (Q-083). Appendix D orders the checks a person
# makes; a catch-all such as `filters` would hide every narrower pattern if it were tested second.
# `ingestion` has no pattern of its own: V4 gates it, and the `filters` hint names it.
CATEGORIES = (
    "grain",
    "binding",
    "time",
    "units_currency",
    "rounding",
    "nulls",
    "reference_data",
    "filters",
)
# Units and currency factors of Appendix D 4: VAT, thousands, cents.
FACTORS = (
    Decimal("1.1"),
    Decimal(1) / Decimal("1.1"),
    Decimal(1000),
    Decimal("0.001"),
    Decimal(100),
    Decimal("0.01"),
)
FACTOR_SLACK = Decimal("0.005")  # a ratio within 0.5 % of a factor
ROUNDING_SHARE = Decimal("0.000001")  # 0.0001 %: one dropped small order is no rounding
BUCKETS = ("other", "unknown")
DAY_LONG = dt.timedelta(days=1)  # more than any time zone moves an hour
MONTH = re.compile(r"^(\d{4})-(\d{2})$")
QUARTER = re.compile(r"^(\d{4})-?[Qq]([1-4])$")
TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")

GUIDE = {
    "grain": "Grain: look for join fan-out and keys that are not unique in the target model.",
    "binding": (
        "Binding divergence: V5b failed, so a renderer differs from the other one. Report it; "
        "do not work around it in the SQL."
    ),
    "time": (
        "Time: rows moved to a neighbouring period. Check the business timezone, truncation and "
        "period edges (to_local before formatting the period)."
    ),
    "units_currency": (
        "Units and currency: the values differ by a constant factor. Check VAT, thousands, cents "
        "and the FX rate rule."
    ),
    "rounding": (
        "Rounding: the differences are tiny. Check whether the legacy rounds after summing or "
        "per row, the scale and the rounding mode of the canonical function."
    ),
    "nulls": "Nulls: one side has null. Check NULL vs empty vs zero, count(col) vs count(*), "
    "outer joins.",
    "reference_data": (
        "Reference data: keys such as OTHER or UNKNOWN differ. Check mappings, OTHER buckets, "
        "test records and late dimensions."
    ),
    "filters": (
        "Filters: rows are included or excluded differently. Check status mappings, bounds, "
        "filters applied in Excel (pivot filters, VBA row deletes, Power Query steps), the "
        "postfilter and RLS parameters. Then ingestion: missed incremental rows, soft deletes, "
        "landing type coercion."
    ),
}
LEGACY_BUG = (
    " If you believe the legacy report is wrong, stop, prove it in analysis.md and propose an "
    "accepted difference; never change tolerances."
)


@dataclass(frozen=True, slots=True)
class Difference:
    """One value that differs between the sides for a key present in both."""

    key: tuple[Any, ...]
    column: str
    legacy: Any
    target: Any


def explain(category: str, evidence: str, *, single: bool = False) -> str:
    """The hint text of a category, with what was seen and, for one difference, the last step."""
    text = GUIDE[category]
    if evidence:
        text += f" Seen: {evidence}."
    return text + (LEGACY_BUG if single else "")


def classify(
    keys: Sequence[str],
    measures: Sequence[str],
    pairs: Sequence[Difference],
    missing: Mapping[tuple[Any, ...], Mapping[str, Any]],
    extra: Mapping[tuple[Any, ...], Mapping[str, Any]],
    *,
    shared: Collection[tuple[Any, ...]] = (),
    binding_diverged: bool = False,
    masked: Collection[str] = frozenset(),
) -> tuple[str, str]:
    """Return the first category that fits, and what showed it.

    `keys` and `measures` are target names; `pairs` the differing values of keys on both sides;
    `missing` and `extra` the measures of keys found only in the legacy or only in the target;
    `shared` every key of both sides.
    Values of a column in `masked` are not quoted (Q-084).
    """
    if binding_diverged:
        return "binding", "the transform bindings disagree"
    found = _time(keys, measures, pairs, missing, extra, masked)
    if not found and not pairs:
        found = _edges(keys, missing, extra, shared)
    if found:
        return "time", found
    if not missing and not extra:
        for category, test in VALUE_TESTS:
            found = test(pairs, masked)
            if found:
                return category, found
    found = _buckets(keys, missing, extra, masked)
    if found:
        return "reference_data", found
    moved = _bucket_key(keys, [*missing, *extra], masked)
    also = f"; keys such as {moved} moved too, so check the mappings as well" if moved else ""
    return "filters", _direction(pairs, missing, extra) + also


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    return None


def _period(value: Any) -> int | None:
    """A period as a whole number, so that neighbours differ by one."""
    if isinstance(value, dt.datetime):
        return None
    if isinstance(value, dt.date):
        return value.toordinal()
    if not isinstance(value, str):
        return None
    if match := MONTH.match(value):
        return int(match.group(1)) * 12 + int(match.group(2))
    if match := QUARTER.match(value):
        return int(match.group(1)) * 4 + int(match.group(2))
    if DAY.match(value):
        try:
            return dt.date.fromisoformat(value).toordinal()
        except ValueError:
            return None
    return None


def _large(a: Decimal | None, b: Decimal | None) -> bool:
    """A difference too big to be rounding."""
    gap = abs((a or Decimal(0)) - (b or Decimal(0)))
    size = max(abs(a or Decimal(0)), abs(b or Decimal(0)))
    return gap > 1 and gap > ROUNDING_SHARE * size


def shown(column: str, value: Any, masked: Collection[str]) -> str:
    """A value as a message quotes it, or the mask for a masked column (Q-084)."""
    if column in masked and value is not None:
        return MASK
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    return str(value)


def _time(
    keys: Sequence[str],
    measures: Sequence[str],
    pairs: Sequence[Difference],
    missing: Mapping[tuple[Any, ...], Mapping[str, Any]],
    extra: Mapping[tuple[Any, ...], Mapping[str, Any]],
    masked: Collection[str],
) -> str:
    """Rows moved to a neighbouring period: neighbours change in opposite directions and
    offset each other by at least half, so the amount moved rather than appeared."""
    involved = [p.key for p in pairs] + list(missing) + list(extra)
    for position, name in enumerate(keys):
        if not involved or any(_period(key[position]) is None for key in involved):
            continue
        changes = [(pair.key, pair.column, pair.legacy, pair.target) for pair in pairs]
        changes += [(k, c, v.get(c), None) for k, v in missing.items() for c in measures]
        changes += [(k, c, None, v.get(c)) for k, v in extra.items() for c in measures]
        moved = _moves(position, changes)
        for rest, by_period in sorted(moved.items(), key=lambda item: str(item[0])):
            for period, change in sorted(by_period.items()):
                after = by_period.get(period + 1)
                if after is not None and _offset(change, after):
                    column = str(rest[-1])
                    return (
                        f"`{column}` changes by {shown(column, change, masked)} and then by "
                        f"{shown(column, after, masked)} in two neighbouring periods of `{name}`"
                    )
    return ""


def _edges(
    keys: Sequence[str],
    missing: Collection[tuple[Any, ...]],
    extra: Collection[tuple[Any, ...]],
    shared: Collection[tuple[Any, ...]],
) -> str:
    """The period moved: one side has rows before those of both, the other side after them, all
    within a day. Rows at one end only may as well be a late load or another bound."""
    if not missing or not extra or not shared:
        return ""
    for position, name in enumerate(keys):
        both = _times(position, shared)
        gone, added = _times(position, missing), _times(position, extra)
        if not both or gone is None or added is None:
            continue
        first, last = min(both), max(both)
        moved = [*gone, *added]
        if any(first <= value <= last for value in moved):
            return ""
        if min(moved) < first - DAY_LONG or max(moved) > last + DAY_LONG:
            return ""
        ends = [{value < first for value in side} for side in (gone, added)]
        if ends not in ([{True}, {False}], [{False}, {True}]):
            return ""
        return (
            f"one side has rows before the first `{name}` of both and the other side after the "
            "last, all within a day, so the period moved"
        )
    return ""


def _times(position: int, keys: Collection[tuple[Any, ...]]) -> list[dt.datetime] | None:
    """The timestamps at a position of the keys, or None when one is no timestamp."""
    found = []
    for key in keys:
        value = key[position]
        if isinstance(value, str) and TIMESTAMP.match(value):  # keys hold ISO text
            value = dt.datetime.fromisoformat(value)
        if not isinstance(value, dt.datetime):
            return None
        found.append(value)
    return found


def _offset(change: Decimal, after: Decimal) -> bool:
    """Opposite directions, and the smaller change is at least half of the larger one."""
    small, large = sorted((abs(change), abs(after)))
    return (change > 0) != (after > 0) and small * 2 >= large


def _moves(
    position: int, changes: Sequence[tuple[tuple[Any, ...], str, Any, Any]]
) -> dict[tuple[Any, ...], dict[int, Decimal]]:
    """Target minus legacy per period, for each other key and measure; small ones left out."""
    moved: dict[tuple[Any, ...], dict[int, Decimal]] = {}
    for key, column, a, b in changes:
        x, y = _number(a), _number(b)
        period = _period(key[position])
        if (x is None and y is None) or period is None or not _large(x, y):
            continue
        rest = (*key[:position], *key[position + 1 :], column)
        moved.setdefault(rest, {})[period] = (y or Decimal(0)) - (x or Decimal(0))
    return moved


def _units(pairs: Sequence[Difference], masked: Collection[str]) -> str:
    ratios = []
    for pair in pairs:
        a, b = _number(pair.legacy), _number(pair.target)
        if a is None or b is None or a == 0 or b == 0:
            continue
        ratios.append(b / a)
    if not ratios or len(ratios) < len(pairs):
        return ""
    for factor in FACTORS:
        if all(abs(r - factor) <= FACTOR_SLACK * factor for r in ratios):
            return f"target / legacy is about {factor.normalize():f} on {len(ratios)} values"
    return _one_factor(pairs)


def _one_factor(pairs: Sequence[Difference]) -> str:
    """The evidence of a factor that nobody listed, such as a wrong exchange rate (Q-126)."""
    columns: dict[str, list[tuple[Decimal, Decimal]]] = {}
    for pair in pairs:
        a, b = _number(pair.legacy), _number(pair.target)
        if a is None or b is None or isinstance(pair.legacy, int):
            return ""  # a count that changes has other rows, never another rate
        columns.setdefault(pair.column, []).append((a, b))
    if (found := one_factor(columns)) is None:
        return ""
    column, factor = found
    count = len(columns[column])
    return f"target / legacy of `{column}` is about {factor:.6f} on each of {count} values"


def _rounding(pairs: Sequence[Difference], masked: Collection[str]) -> str:
    if all(isinstance(value, int) for pair in pairs for value in (pair.legacy, pair.target)):
        return ""  # nobody rounds a count or a rank: one more is a row, or another order
    largest = Decimal(0)
    for pair in pairs:
        a, b = _number(pair.legacy), _number(pair.target)
        if a is None or b is None:
            return ""
        unit = Decimal(1).scaleb(min(_exponent(a), _exponent(b), 0))
        gap = abs(a - b)
        if gap > unit and gap > ROUNDING_SHARE * max(abs(a), abs(b)):
            return ""
        largest = max(largest, gap)
    if not pairs:
        return ""
    if any(pair.column in masked for pair in pairs):
        return "every difference is within one unit of the scale"
    return f"the largest difference is {largest.normalize():f}"


def _exponent(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    return exponent if isinstance(exponent, int) else 0


def _nulls(pairs: Sequence[Difference], masked: Collection[str]) -> str:
    for pair in pairs:
        if (pair.legacy is None) != (pair.target is None):
            other = pair.target if pair.legacy is None else pair.legacy
            side = "legacy" if pair.legacy is None else "target"
            value = MASK if pair.column in masked else repr(other)
            return f"`{pair.column}` is null in the {side} and {value} on the other side"
    return ""


def _buckets(
    keys: Sequence[str],
    missing: Mapping[tuple[Any, ...], Mapping[str, Any]],
    extra: Mapping[tuple[Any, ...], Mapping[str, Any]],
    masked: Collection[str],
) -> str:
    """A key such as OTHER is on one side only. A missing mapping moves rows into such a bucket or
    out of it; when rows move between two other values too, the rule differs (Q-126)."""
    for key in [*missing, *extra]:
        for position, (name, value) in enumerate(zip(keys, key, strict=True)):
            if _is_bucket(value) and not _other_moves(position, missing, extra):
                side = "legacy" if key in missing else "target"
                return f"`{name}` = {shown(name, value, masked)} exists only in the {side}"
    return ""


def _bucket_key(
    keys: Sequence[str], found: Sequence[tuple[Any, ...]], masked: Collection[str]
) -> str:
    """The first key value such as OTHER, as the message quotes it."""
    for key in found:
        for name, value in zip(keys, key, strict=True):
            if _is_bucket(value):
                return f"`{name}` = {shown(name, value, masked)}"
    return ""


def _is_bucket(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() in BUCKETS


def _other_moves(
    position: int, missing: Collection[tuple[Any, ...]], extra: Collection[tuple[Any, ...]]
) -> bool:
    """True when a row changed the key at a position from one real value to another."""
    gone, added = (
        {
            (*key[:position], *key[position + 1 :])
            for key in side
            if key[position] is not None and not _is_bucket(key[position])
        }
        for side in (missing, extra)
    )
    return bool(gone & added)


def _direction(
    pairs: Sequence[Difference],
    missing: Mapping[tuple[Any, ...], Mapping[str, Any]],
    extra: Mapping[tuple[Any, ...], Mapping[str, Any]],
) -> str:
    if missing or extra:
        return f"{len(missing)} keys only in the legacy and {len(extra)} only in the target"
    if column := _swapped(pairs):
        return (
            f"`{column}` has the same values on other keys, so the order differs: check how a "
            "ranking breaks ties"
        )
    signs = set()
    for pair in pairs:
        a, b = _number(pair.legacy), _number(pair.target)
        if a is not None and b is not None and a != b:
            signs.add(b > a)
    if signs == {True}:
        return "the target is higher on every differing value: it includes rows the legacy drops"
    if signs == {False}:
        return "the target is lower on every differing value: it drops rows the legacy keeps"
    return "no pattern in the differences"


def _swapped(pairs: Sequence[Difference]) -> str:
    """The only column that differs, when both sides hold the same values on other keys."""
    columns = {pair.column for pair in pairs}
    legacy = sorted(str(pair.legacy) for pair in pairs)
    target = sorted(str(pair.target) for pair in pairs)
    return pairs[0].column if len(columns) == 1 and legacy == target else ""


VALUE_TESTS = (("units_currency", _units), ("rounding", _rounding), ("nulls", _nulls))
