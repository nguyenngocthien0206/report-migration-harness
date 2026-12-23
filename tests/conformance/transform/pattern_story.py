"""The source states that `test_patterns.py` plays through every binding, with fixed run times.

What each run must leave is in `pattern_model.py`. Every line of data is there for one rule: the
comments say which.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

type Row = dict[str, Any]
type Rows = list[Row]
type Sources = dict[str, Rows]


@dataclass(frozen=True, slots=True)
class Step:
    """One run: its `--run-at`, the same moment in UTC, and the sources it reads."""

    name: str
    run_at: str
    moment: dt.datetime
    sources: Sources = field(repr=False)
    full_refresh: bool = False


def _at(day: int, hour: int = 0) -> dt.datetime:
    return dt.datetime(2026, 1, day, hour)


def _item(
    item_id: int,
    region: str = "HN",
    grade: str | None = "A",
    note: str | None = None,
    changed: int = 1,
    **more: Any,
) -> Row:
    row: Row = {
        "item_id": item_id,
        "region": region,
        "grade": grade,
        "note": note,
        "amount": Decimal(item_id * 100) + Decimal("0.25"),
        "changed_at": _at(changed),
        "ordered_at": _at(1, 8),
        "shipped_at": None,
        "delivered_on": None,
    }
    assert set(more) <= set(row)
    return row | more


def _items_loaded() -> dict[int, Row]:
    rows = [
        _item(1),  # never changes
        _item(2),
        _item(3, note="first"),
        _item(4, grade=None),
        _item(5, grade="B"),
        _item(6),
        _item(7),
        _item(9),
        _item(10),
        _item(11),
        _item(12),
        _item(13, shipped_at=_at(3, 9)),
        _item(14, note="old"),
        _item(17, grade=None),
        _item(18, changed=5),
    ]
    return {row["item_id"]: row for row in rows}


def _items_changed() -> dict[int, Row]:
    rows = _items_loaded()
    del rows[12]  # leaves the source and never returns
    rows[2] = _item(2, region="HCM", changed=10)
    rows[3]["note"] = "second"  # untracked, and `changed_at` does not move
    rows[4] = _item(4, grade="A", changed=10)  # null to a value
    rows[5] = _item(5, grade=None, changed=10)  # a value to null
    rows[8] = _item(8, changed=9)  # new
    rows[9]["region"] = "DN"  # tracked, but `changed_at` does not move
    rows[11] = _item(11, region="HCM", changed=10)
    rows[13] = _item(13, shipped_at=None, delivered_on=dt.date(2026, 1, 7), changed=10)
    rows[14]["note"] = "new"  # untracked now, tracked in the next step
    rows[17] = _item(17, grade="", changed=10)  # null to empty text, which is no null
    rows[18]["region"], rows[18]["changed_at"] = "DN", _at(2)  # `changed_at` goes back
    return rows


def _items_deleted() -> dict[int, Row]:
    rows = _items_changed()
    del rows[6], rows[7]  # both return in the next step
    rows[10]["changed_at"] = _at(12)  # nothing but `changed_at` moves
    rows[14] = _item(14, region="DN", note="new", changed=12)
    rows[13]["delivered_on"] = None  # a milestone vanishes from the source: it stays
    rows[15] = _item(15, changed=3)  # new, changed long before
    return rows


def _items_returned() -> dict[int, Row]:
    rows = _items_deleted()
    rows[6] = _item(6)  # returns as it was
    rows[7] = _item(7, region="DN", grade=None, changed=14)
    rows[11] = _item(11, region="HN", changed=14)  # back to its first region
    rows[13] = _item(
        13, region="HCM", shipped_at=_at(4, 10), delivered_on=dt.date(2026, 1, 9), changed=14
    )
    return rows


def _pair(part_a: str, part_b: str, label: str) -> Row:
    return {"part_a": part_a, "part_b": part_b, "label": label}


# The first two keys read the same once their parts are joined with `|`.
PIPE = ("A|B", "C"), ("A", "B|C")


def _shares(**people: str) -> Rows:
    """Weights by `a<account>p<person>`."""
    rows = []
    for name, share in people.items():
        account, person = name.removeprefix("a").split("p")
        rows.append({"account_id": int(account), "person_id": int(person), "share": Decimal(share)})
    return rows


def _event(event_id: int, member: str | None, day: int) -> Row:
    return {
        "event_id": event_id,
        "member_code": member,
        "event_at": _at(day, 12),
        "amount": Decimal(event_id * 10),
    }


def _members(*codes: str) -> Rows:
    return [{"member_code": code, "member_key": 1000 + int(code[1:])} for code in codes]


def _holiday(day: str, name: str) -> Row:
    return {"holiday_date": dt.date.fromisoformat(day), "holiday_name": name}


NEW_YEAR = (_holiday("2026-01-01", "New Year"), _holiday("2027-01-01", "New Year"))
EVENTS = (
    _event(1, "M1", 1),
    _event(2, "M2", 1),  # its member arrives after the lookback: unknown until a full refresh
    _event(3, "M3", 4),  # its member arrives inside the lookback
    _event(4, None, 5),  # names no member at all
    _event(5, "M5", 9),
    _event(6, "M1", 12),
)
THIRD = "0.333333"


def _story() -> tuple[Step, ...]:
    load: Sources = {
        "pattern_item": list(_items_loaded().values()),
        "pattern_pair": [
            _pair(*PIPE[0], "one"),
            _pair(*PIPE[1], "two"),
            _pair("B", "", "x"),
            _pair("B", "B", "y"),
        ],
        "pattern_share": _shares(a1p1="1", a2p1="0.25", a2p2="0.75", a3p1="0.5", a3p3="0.5"),
        "pattern_event": list(EVENTS[:4]),
        "pattern_member": _members("M1"),
        "pattern_holiday": list(NEW_YEAR),
    }
    change = load | {
        "pattern_item": list(_items_changed().values()),
        "pattern_pair": [
            _pair(*PIPE[0], "changed"),
            _pair(*PIPE[1], "two"),
            _pair("B", "", "x"),
            _pair("B", "B", "y"),
            _pair("B", "C", "z"),
        ],
        # Three thirds and seven sevenths, each rounded to six decimals.
        "pattern_share": _shares(
            a1p1="0.4", a1p2="0.6", a2p1=THIRD, a2p2=THIRD, a2p3=THIRD,
            **{f"a4p{n}": "0.142857" for n in range(1, 8)},
        ),
        "pattern_member": _members("M1", "M2", "M3"),
        "pattern_holiday": [*NEW_YEAR, _holiday("2028-02-29", "Leap Day / Inventory")],
    }  # fmt: skip
    delete = change | {
        "pattern_item": list(_items_deleted().values()),
        "pattern_pair": [_pair(*PIPE[0], "changed"), _pair("B", "B", "y"), _pair("B", "C", "z")],
        "pattern_event": list(EVENTS[:5]),
        "pattern_holiday": [NEW_YEAR[1]],
    }
    back = delete | {
        "pattern_item": list(_items_returned().values()),
        "pattern_pair": [
            _pair(*PIPE[0], "changed"),
            _pair(*PIPE[1], "two"),
            _pair("B", "", "new"),
            _pair("B", "B", "y"),
            _pair("B", "C", "z"),
        ],
        "pattern_event": list(EVENTS),
        "pattern_member": _members("M1", "M2", "M3", "M5"),
    }
    return (
        Step("load", "2026-02-01T00:00:00Z", dt.datetime(2026, 2, 1), load),
        # An offset is converted: 05:30 in UTC+7 is the evening before in UTC.
        Step("change", "2026-02-03T05:30:00+07:00", dt.datetime(2026, 2, 2, 22, 30), change),
        # Without an offset it is UTC.
        Step("delete", "2026-02-03T00:00:00", dt.datetime(2026, 2, 3), delete),
        Step("return", "2026-02-04T00:00:00.25Z", dt.datetime(2026, 2, 4, 0, 0, 0, 250000), back),
        Step("repeat", "2026-02-05T00:00:00Z", dt.datetime(2026, 2, 5), back),
        Step("refresh", "2026-02-06T00:00:00Z", dt.datetime(2026, 2, 6), back, full_refresh=True),
    )


STORY = _story()
