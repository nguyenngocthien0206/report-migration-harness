"""The story of `test_patterns.py` tells a right pattern from plausible wrong ones.

Every wrong rule here is a mistake that a binding could make. Replayed over the same source states,
each one must leave other rows than the model at some step, or the conformance suite would not see
it. No binding runs here.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace

import pytest
from pattern_fixtures import (
    ACCUMULATING,
    BUSINESS,
    LATE,
    SCD0,
    SCD1,
    SCD2,
    SCD2_IGNORE,
    SCD2_PAIR,
    SNAPSHOT_CHECK,
    SNAPSHOT_TIME,
)
from pattern_model import (
    FLAGGED,
    PROGRESS,
    RUNS,
    TRACKED,
    Run,
    Validity,
    facts,
    merged_window,
    replay,
    take,
    upserted,
    versioned,
)
from pattern_story import PIPE, Row, Rows, Step
from transform_support import row_hash


def items(step: Step, *names: str) -> Rows:
    return take(step.sources["pattern_item"], *names)


def history(compare: tuple[str, ...] = TRACKED, close: bool = True, flag: bool = True) -> Run:
    names = FLAGGED if flag else Validity()
    return lambda old, s: versioned(
        old, items(s, *BUSINESS), ["item_id"], s.moment, names, compare, close_missing=close
    )


def rebuilt(name: str) -> Run:
    """The relation is replaced on every run, so what left the source goes."""
    return lambda _, step: RUNS[name]([], step)


def _nulls_never_differ(old: Rows, step: Step) -> Rows:
    """`<>` instead of `is distinct from`: a change from or to null is missed."""
    there = {row["item_id"]: row for row in old if row["valid_to"] is None}

    def seen(row: Row) -> Row:
        before = there.get(row["item_id"])
        if before is None:
            return row
        return row | {n: before[n] for n in TRACKED if row[n] is None or before[n] is None}

    return versioned(
        old,
        [seen(row) for row in items(step, *BUSINESS)],
        ["item_id"],
        step.moment,
        FLAGGED,
        TRACKED,
        close_missing=True,
    )


def _joined_keys(old: Rows, step: Step) -> Rows:
    """The key parts are joined with `|`, so two different keys close each other's version."""
    rows = RUNS[SCD2_PAIR](old, step)
    pipes = [r for r in rows if (r["part_a"], r["part_b"]) in PIPE]
    if any(row["valid_to"] == step.moment for row in pipes):
        for row in pipes:
            if row["valid_to"] is None and row["valid_from"] != step.moment:
                row["valid_to"], row["is_current"] = step.moment, False
    return rows


def _first_milestone_wins(old: Rows, step: Step) -> Rows:
    there = {row["item_id"]: row for row in old}
    names = ("shipped_at", "delivered_on")
    return [
        row
        | {
            n: there[row["item_id"]][n]
            for n in names
            if row["item_id"] in there and there[row["item_id"]][n] is not None
        }
        for row in RUNS[ACCUMULATING](old, step)
    ]


def _utc_forgotten(run: Run) -> Run:
    """`05:30+07:00` read as 05:30 UTC."""

    def with_wall_time(old: Rows, step: Step) -> Rows:
        wall = dt.datetime.fromisoformat(step.run_at).replace(tzinfo=None)
        return run(old, replace(step, moment=wall))

    return with_wall_time


WRONG: dict[str, tuple[str, Run]] = {
    "scd0_overwrites": (SCD0, lambda old, s: upserted(old, items(s, *BUSINESS), ["item_id"])),
    "scd0_forgets_deleted_keys": (SCD0, rebuilt(SCD0)),
    "scd1_forgets_deleted_keys": (SCD1, rebuilt(SCD1)),
    "scd1_keeps_the_first_values": (
        SCD1,
        lambda old, s: upserted(old, RUNS[SCD1]([], s), ["item_id"], update=False),
    ),
    "milestones_are_erased": (
        ACCUMULATING,
        lambda old, s: upserted(old, items(s, *PROGRESS), ["item_id"]),
    ),
    "milestones_are_never_corrected": (ACCUMULATING, _first_milestone_wins),
    "history_misses_nulls": (SCD2, _nulls_never_differ),
    "history_does_not_close_deleted_keys": (SCD2, history(close=False)),
    "history_closes_deleted_keys_when_told_to_ignore_them": (
        SNAPSHOT_CHECK,
        history(close=True, flag=False),
    ),
    "history_follows_untracked_columns": (SCD2, history(compare=(*TRACKED, "note"))),
    "history_follows_one_tracked_column_only": (SCD2, history(compare=("region",))),
    "history_is_rebuilt": (SCD2_IGNORE, rebuilt(SCD2_IGNORE)),
    "history_reads_the_offset_wrong": (SCD2, _utc_forgotten(RUNS[SCD2])),
    "history_joins_its_key_parts": (SCD2_PAIR, _joined_keys),
    "timestamp_snapshot_starts_at_the_run_time": (
        SNAPSHOT_TIME,
        lambda old, s: versioned(
            old,
            items(s, *BUSINESS, "changed_at"),
            ["item_id"],
            s.moment,
            Validity(),
            compare=["changed_at"],
        ),
    ),
    "late_facts_without_a_lookback": (
        LATE,
        lambda old, s: merged_window(
            old, facts(s.sources), ["event_id"], "event_at", dt.timedelta(0)
        ),
    ),
    "late_facts_are_rebuilt": (LATE, rebuilt(LATE)),
}


@pytest.mark.parametrize("case", WRONG)
def test_the_story_shows_the_mistake(case: str) -> None:
    name, wrong = WRONG[case]
    right, other = replay(RUNS[name]), replay(wrong)
    differ = [
        step
        for step in right
        if sorted(map(row_hash, right[step])) != sorted(map(row_hash, other[step]))
    ]
    assert differ, f"no step of the story notices that {case}"
