"""What each modeling pattern must leave after each run, computed in Python (SPEC 32).

`RUNS` says what one run does to the rows that are there; `replay()` folds it over the story of
`pattern_story.py`. Nothing here reads the harness, its SQL or a built relation, so a binding is
compared with the semantics and not with another binding.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pattern_fixtures import (
    ACCUMULATING,
    BRIDGE,
    BUSINESS,
    CALENDAR,
    CALENDAR_COLUMNS,
    CALENDAR_FIELDS,
    CALENDAR_VIEW,
    LATE,
    LOOKBACK_DAYS,
    SCD0,
    SCD1,
    SCD2,
    SCD2_IGNORE,
    SCD2_PAIR,
    SHORT_CALENDAR,
    SNAPSHOT_CHECK,
    SNAPSHOT_TIME,
    UNKNOWN,
)
from pattern_story import STORY, Row, Rows, Sources, Step

# --- the rules ----------------------------------------------------------------------------------


def _key(row: Row, names: Sequence[str]) -> tuple[Any, ...]:
    return tuple(row[name] for name in names)


def upserted(
    old: Rows, source: Rows, key: Sequence[str], update: bool = True, keep: Sequence[str] = ()
) -> Rows:
    """One row per key. Keys that left the source stay; `keep` columns are never erased."""
    rows = {_key(row, key): dict(row) for row in old}
    for new in source:
        there = rows.get(_key(new, key))
        if there is None:
            rows[_key(new, key)] = dict(new)
        elif update:
            kept = {name: there[name] for name in keep if new[name] is None}
            rows[_key(new, key)] = {**new, **kept}
    return list(rows.values())


@dataclass(frozen=True, slots=True)
class Validity:
    """Names of the columns that a history writes."""

    start: str = "valid_from"
    end: str = "valid_to"
    flag: str | None = None


def versioned(
    old: Rows,
    source: Rows,
    key: Sequence[str],
    run_at: dt.datetime,
    names: Validity,
    compare: Sequence[str] = (),
    updated_at: str | None = None,
    close_missing: bool = False,
) -> Rows:
    """One row per version, with half-open intervals and at most one open version per key."""
    rows = [dict(row) for row in old]
    is_open = {_key(row, key): row for row in rows if row[names.end] is None}

    def close(row: Row, moment: dt.datetime) -> None:
        row[names.end] = moment
        if names.flag:
            row[names.flag] = False

    for new in source:
        moment = new[updated_at] if updated_at else run_at
        there = is_open.pop(_key(new, key), None)
        if there is not None:
            changed = (
                new[updated_at] > there[names.start]
                if updated_at
                else any(new[name] != there[name] for name in compare)
            )
            if not changed:
                continue
            close(there, moment)
        flag = {names.flag: True} if names.flag else {}
        rows.append({**new, names.start: moment, names.end: None, **flag})
    if close_missing:
        for row in is_open.values():  # what no source row took out
            close(row, run_at)
    return rows


def merged_window(
    old: Rows, result: Rows, key: Sequence[str], cursor: str, lookback: dt.timedelta
) -> Rows:
    """An incremental merge: only rows from the highest cursor minus the lookback on are written."""
    if not old:
        return [dict(row) for row in result]
    start = max(row[cursor] for row in old) - lookback
    return upserted(old, [row for row in result if row[cursor] >= start], key)


def surrogate_key(*values: object) -> str:
    """SHA-256 of the values joined by `|`, nulls as `\\N` (SPEC 32 rule 1)."""
    text = "|".join("\\N" if value is None else str(value) for value in values)
    return hashlib.sha256(text.encode()).hexdigest()


def calendar_row(day: dt.date, fiscal_start: int, week_start: str, holidays: Rows) -> Row:
    """One day by the descriptions of `packs/core/reference-contracts/calendar.odcs.yaml`."""

    def last_day(year: int, month: int) -> dt.date:
        following = dt.date(year + month // 12, month % 12 + 1, 1)
        return following - dt.timedelta(days=1)

    quarter = (day.month + 2) // 3
    back = day.isoweekday() - 1 if week_start == "monday" else day.isoweekday() % 7
    fiscal_month = (day.month - fiscal_start) % 12 + 1
    ends_next_year = fiscal_start != 1 and day.month >= fiscal_start
    names = [row["holiday_name"] for row in holidays if row["holiday_date"] == day]
    return {
        "calendar_date": day,
        "calendar_year": day.year,
        "calendar_quarter": quarter,
        "calendar_month": day.month,
        "month_start_date": day.replace(day=1),
        "month_end_date": last_day(day.year, day.month),
        "quarter_start_date": dt.date(day.year, 3 * quarter - 2, 1),
        "quarter_end_date": last_day(day.year, 3 * quarter),
        "week_start_date": day - dt.timedelta(days=back),
        "iso_year": day.isocalendar().year,
        "iso_week": day.isocalendar().week,
        "day_of_week": day.isoweekday(),
        "is_weekend": day.isoweekday() >= 6,
        "fiscal_year": day.year + ends_next_year,
        "fiscal_quarter": (fiscal_month + 2) // 3,
        "fiscal_month": fiscal_month,
        "is_holiday": bool(names),
        "holiday_name": names[0] if names else None,
    }


def calendar_rows(fields: Mapping[str, Any], names: Sequence[str], holidays: Rows) -> Rows:
    """Every day from `start` to `end`, both included, with the columns of a contract."""
    first, last = dt.date.fromisoformat(fields["start"]), dt.date.fromisoformat(fields["end"])
    rows = [
        calendar_row(
            first + dt.timedelta(days=n),
            fields["fiscal_year_start_month"],
            fields["week_start"],
            holidays,
        )
        for n in range((last - first).days + 1)
    ]
    return [{name: row[name] for name in names} for row in rows]


# --- one run of each transform ------------------------------------------------------------------


def take(rows: Iterable[Row], *names: str) -> Rows:
    return [{name: row[name] for name in names} for row in rows]


def facts(sources: Sources) -> Rows:
    keys = {row["member_code"]: row["member_key"] for row in sources["pattern_member"]}
    return [
        {
            "event_id": row["event_id"],
            "member_key": keys.get(row["member_code"], UNKNOWN),
            "event_at": row["event_at"],
            "amount": row["amount"],
        }
        for row in sources["pattern_event"]
    ]


TRACKED = ("region", "grade")
FLAGGED = Validity(flag="is_current")
OTHER_NAMES = Validity("effective_from", "effective_to", "is_latest")
PROGRESS = ("item_id", "region", "ordered_at", "shipped_at", "delivered_on")

type Run = Callable[[Rows, Step], Rows]

RUNS: dict[str, Run] = {
    SCD0: lambda old, s: upserted(
        old, take(s.sources["pattern_item"], *BUSINESS), ["item_id"], update=False
    ),
    SCD1: lambda old, s: upserted(
        old,
        [
            {"item_key": surrogate_key(row["item_id"], row["grade"]), **row}
            for row in take(s.sources["pattern_item"], *BUSINESS)
        ],
        ["item_id"],
    ),
    ACCUMULATING: lambda old, s: upserted(
        old,
        take(s.sources["pattern_item"], *PROGRESS),
        ["item_id"],
        keep=("shipped_at", "delivered_on"),
    ),
    SCD2: lambda old, s: versioned(
        old,
        take(s.sources["pattern_item"], *BUSINESS),
        ["item_id"],
        s.moment,
        FLAGGED,
        compare=TRACKED,
        close_missing=True,
    ),
    SCD2_IGNORE: lambda old, s: versioned(
        old,
        take(s.sources["pattern_item"], *BUSINESS),
        ["item_id"],
        s.moment,
        OTHER_NAMES,
        compare=TRACKED,
    ),
    SCD2_PAIR: lambda old, s: versioned(
        old,
        s.sources["pattern_pair"],
        ["part_a", "part_b"],
        s.moment,
        FLAGGED,
        compare=["label"],
        close_missing=True,
    ),
    SNAPSHOT_CHECK: lambda old, s: versioned(
        old,
        take(s.sources["pattern_item"], *BUSINESS),
        ["item_id"],
        s.moment,
        Validity(),
        compare=TRACKED,
    ),
    SNAPSHOT_TIME: lambda old, s: versioned(
        old,
        take(s.sources["pattern_item"], *BUSINESS, "changed_at"),
        ["item_id"],
        s.moment,
        Validity(),
        updated_at="changed_at",
    ),
    BRIDGE: lambda _, s: [dict(row) for row in s.sources["pattern_share"]],
    CALENDAR: lambda _, s: calendar_rows(
        CALENDAR_FIELDS[CALENDAR], tuple(CALENDAR_COLUMNS), s.sources["pattern_holiday"]
    ),
    CALENDAR_VIEW: lambda _, s: calendar_rows(
        CALENDAR_FIELDS[CALENDAR_VIEW], SHORT_CALENDAR, s.sources["pattern_holiday"]
    ),
    LATE: lambda old, s: merged_window(
        old, facts(s.sources), ["event_id"], "event_at", dt.timedelta(days=LOOKBACK_DAYS)
    ),
}


def replay(run: Run, story: Sequence[Step] = STORY) -> dict[str, Rows]:
    """The rows after every step. A full refresh starts from nothing."""
    rows: Rows = []
    found = {}
    for step in story:
        rows = run([] if step.full_refresh else rows, step)
        found[step.name] = [dict(row) for row in rows]
    return found


def in_order(rows: Rows, names: Sequence[str]) -> Rows:
    """Rows with their columns in the order of the contract."""
    assert all(set(row) == set(names) for row in rows), "the model has other columns"
    return [{name: row[name] for name in names} for row in rows]
