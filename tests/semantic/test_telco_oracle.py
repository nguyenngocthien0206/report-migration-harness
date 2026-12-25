"""`telco_oracle.py` itself, against numbers worked out by hand.

The oracle judges the fixtures of the pack, so a mistake in it would blame the pack or hide one.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest
from telco_oracle import METRICS, MISTAKES, expected_rows

FEBRUARY, MARCH = "2026-02-01", "2026-03-01"


def person(
    number: int, flags: str, month: str = FEBRUARY, kind: str = "PREPAID", reason: str | None = None
) -> dict[str, Any]:
    """`flags`: active at the end before, on the first day and at the end, as `ynn`."""
    before, start, end = (flag == "y" for flag in flags)
    return {
        "month_start": month,
        "subscriber_id": number,
        "subscription_type": kind,
        "is_active_at_previous_end": before,
        "is_active_at_start": start,
        "is_active_at_end": end,
        "churn_reason": reason,
    }


def usage(day: str, number: int, charge: str, test: bool = False) -> dict[str, Any]:
    return {
        "usage_date": day,
        "subscriber_id": number,
        "msisdn_prefix": "840098" if test else "840010",
        "subscription_type": "PREPAID",
        "is_test_sim": test,
        "voice_minutes": 10,
        "data_mb": 100,
        "charge_amount": charge,
        "currency_code": "VND",
    }


PEOPLE = {
    "subscriber_status_history": [
        person(1, "yyy"),
        person(2, "yyn", reason="PORT_OUT"),
        person(3, "yyn"),  # silent for 90 days: lost without a reason
        person(4, "nyy"),  # joined on the first day
        person(5, "nnn", reason="PORT_OUT"),  # joined on the second day and left
        person(6, "ynn", reason="PORT_OUT"),  # left on the first day: not in the base
        person(7, "nny", kind="POSTPAID"),
        person(8, "nyn", reason="PORT_OUT"),  # joined on the first day and left
        person(9, "nnn", MARCH),
    ]
}
USAGE = {
    "usage_daily": [
        usage("2026-02-01", 1, "100"),
        usage("2026-02-01", 2, "50"),
        usage("2026-02-02", 1, "60.5"),
        usage("2026-02-02", 9, "9000", test=True),
        usage("2026-03-31", 9, "9000", test=True),  # no customer in March
    ]
}


def test_status_metrics_by_hand() -> None:
    wanted: dict[str, tuple[Any, Any]] = {
        "active_subscribers": (3, 0),  # 1, 4, 7
        "opening_active_subscribers": (5, 0),  # 1, 2, 3, 4, 8
        "churned_subscribers": (3, 0),  # 2, 3, 8
        "prepaid_active_subscribers": (2, 0),
        "net_adds": (-1, 0),  # 3 at the end; 1, 2, 3 and 6 at the end before
        "churn_rate": (Fraction(3, 5), None),
        "prepaid_postpaid_mix": (Fraction(6667, 10000), None),
    }
    for name, (february, march) in wanted.items():
        assert expected_rows(name, PEOPLE) == {FEBRUARY: february, MARCH: march}, name


def test_usage_metrics_by_hand() -> None:
    wanted: dict[str, Any] = {
        "average_daily_active_subscribers": Fraction(1071, 10000),  # 3 / 28
        "arpu": Fraction(196467, 100),  # 210.5 x 28 / 3 = 1964.666...
        "mou": Fraction(280),  # 30 x 28 / 3
        "data_usage_per_subscriber": Fraction(2800),
        "calendar_days_in_month": Fraction(28),
    }
    for name, value in wanted.items():
        assert expected_rows(name, USAGE) == {FEBRUARY: value}, name
    assert expected_rows("usage_revenue", USAGE) == {
        "2026-02-01": 150,
        "2026-02-02": Fraction(121, 2),
    }
    assert expected_rows("active_subscriber_days", USAGE) == {"2026-02-01": 2, "2026-02-02": 1}


def test_recharges_count_on_the_local_day() -> None:
    row = {"recharged_at": "2026-05-31T17:00:00Z", "recharge_date": "2026-06-01", "amount": "10.5"}
    given: dict[str, list[dict[str, Any]]] = {"recharges": [row, {**row, "amount": 20}]}
    assert expected_rows("recharge_amount", given) == {"2026-06-01": Fraction(61, 2)}
    assert expected_rows("recharge_count", given) == {"2026-06-01": 2}
    assert MISTAKES["recharge_count", "by UTC day"](given) == {"2026-05-31": 2}


@pytest.mark.parametrize(
    ("name", "mistake"), MISTAKES, ids=[f"{name}-{mistake}" for name, mistake in MISTAKES]
)
def test_a_mistake_gives_another_answer(name: str, mistake: str) -> None:
    """Otherwise no fixture could ever show it."""
    late = {"recharged_at": "2026-05-31T17:00:00Z", "recharge_date": "2026-06-01", "amount": 1}
    given = PEOPLE | USAGE | {"recharges": [late]}
    assert MISTAKES[name, mistake](given) != METRICS[name](given)
