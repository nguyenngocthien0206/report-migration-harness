"""`marketing_oracle.py` itself, against numbers worked out by hand.

The oracle judges the fixtures of the pack, so a mistake in it would blame the pack or hide one.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest
from marketing_oracle import METRICS, MISTAKES, expected_rows

MARCH, APRIL, MAY = "2026-03-01", "2026-04-01", "2026-05-01"
D31, D01, D02, D03 = "2026-03-31", "2026-04-01", "2026-04-02", "2026-05-03"


def spend(day: str, amount: str, code: str, shown: int, clicked: int) -> dict[str, Any]:
    return {
        "spend_date": day,
        "campaign_code": f"CP{shown}",
        "spend_amount": amount,
        "currency_code": code,
        "impressions": shown,
        "clicks": clicked,
    }


def order(
    at: str, day: str, revenue: str, touch: str | None, new: bool | None = False, code: str = "VND"
) -> dict[str, Any]:
    return {
        "order_id": f"WEB-{at}",
        "converted_at": f"{at}Z",
        "conversion_date": day,
        "revenue": revenue,
        "currency_code": code,
        "is_new_customer": new,
        "last_campaign_touch_at": None if touch is None else f"{touch}Z",
    }


def rate(day: str, value: str, code: str = "USD", kind: str = "FIRST_DAY") -> dict[str, Any]:
    return {
        "rate_date": day,
        "from_currency": code,
        "to_currency": "VND",
        "rate_type": kind,
        "rate": value,
    }


GIVEN: dict[str, list[dict[str, Any]]] = {
    "ad_spend_daily": [
        spend(D31, "10", "USD", 1000, 20),  # 10 x 25000
        spend(D01, "0.01", "USD", 100, 4),  # 252.004
        spend(D01, "0.01", "USD", 300, 2),  # 252.004: the day is 504.008, not 2 x 252.00
        spend(D02, "2", "USD", 500, 0),  # 50400.8
        spend(D02, "1000", "VND", 500, 10),
        spend(D03, "1", "EUR", 100, 1),  # no rate
        spend(D03, "5", "VND", 100, 1),
    ],
    "conversions": [
        # exactly seven days, and an order after midnight at home
        order("2026-03-31T18:00:00", D01, "100", "2026-03-24T18:00:00", True),
        # one second more than seven days, the same number of dates
        order("2026-04-02T03:00:01", D02, "200", "2026-03-26T03:00:00", None),
        order("2026-04-02T04:00:00", D02, "2", "2026-04-02T04:00:00", False, "USD"),
        order("2026-04-02T05:00:00", D02, "400", None, True),
        order("2026-04-02T06:00:00", D02, "0", "2026-03-10T06:00:00", True),
        order("2026-05-03T05:00:00", D03, "7", "2026-05-03T04:00:00"),
        order("2026-05-03T06:00:00", D03, "1", "2026-05-03T04:00:00", True, "EUR"),
    ],
    "fx_rates": [
        rate(MARCH, "25000"),
        rate(APRIL, "25200.4"),
        rate(D02, "99999", kind="DAILY"),
        rate(D03, "30000", code="EUR"),  # not the first day of the month
    ],
}


def test_spend_metrics_by_hand() -> None:
    assert expected_rows("ad_spend", GIVEN) == {
        D31: 250000,
        D01: Fraction(50401, 100),
        D02: Fraction(514008, 10),
        D03: None,
    }
    assert expected_rows("impressions", GIVEN) == {D31: 1000, D01: 400, D02: 1000, D03: 200}
    assert expected_rows("clicks", GIVEN) == {D31: 20, D01: 6, D02: 10, D03: 2}
    assert expected_rows("ctr", GIVEN) == {
        D31: Fraction(2, 100),
        D01: Fraction(15, 1000),
        D02: Fraction(1, 100),
        D03: Fraction(1, 100),
    }
    assert expected_rows("cpc", GIVEN) == {
        D31: 12500,
        D01: 84,  # 84.0016...
        D02: Fraction(514008, 100),
        D03: None,
    }
    assert expected_rows("cpm", GIVEN) == {
        D31: 250000,
        D01: Fraction(126003, 100),  # 1260.025
        D02: Fraction(514008, 10),
        D03: None,
    }


def test_order_metrics_by_hand() -> None:
    assert expected_rows("conversions", GIVEN) == {D01: 1, D02: 4, D03: 2}
    assert expected_rows("conversion_revenue", GIVEN) == {
        D01: 100,
        D02: Fraction(510008, 10),
        D03: None,
    }
    assert expected_rows("attributed_conversions", GIVEN) == {D01: 1, D02: 1, D03: 2}
    assert expected_rows("attributed_revenue", GIVEN) == {
        D01: 100,
        D02: Fraction(504008, 10),
        D03: None,
    }
    assert expected_rows("new_customers", GIVEN) == {D01: 1, D02: 2, D03: 1}


def test_monthly_ratios_by_hand() -> None:
    """April: 504.01 + 51400.8 = 51904.81 spent; 100 + 50400.8 attributed."""
    spent, gained = Fraction(5190481, 100), Fraction(505008, 10)
    assert expected_rows("cpa", GIVEN) == {
        MARCH: None,
        APRIL: Fraction(2595241, 100),  # 25952.405
        MAY: None,
    }
    assert expected_rows("cac", GIVEN)[APRIL] == Fraction(1730160, 100)
    assert expected_rows("roas", GIVEN) == {MARCH: None, APRIL: Fraction(9730, 10000), MAY: None}
    assert abs(gained / spent - Fraction(9730, 10000)) < Fraction(5, 100000)


@pytest.mark.parametrize(
    ("name", "mistake"), MISTAKES, ids=[f"{name}-{mistake}" for name, mistake in MISTAKES]
)
def test_a_mistake_gives_another_answer(name: str, mistake: str) -> None:
    """Otherwise no fixture could ever show it."""
    june = {
        "ad_spend_daily": [
            spend("2026-06-02", "1", "USD", 100, 1),  # no rate in June, but the revenue is known
            spend("2026-06-02", "5", "VND", 100, 1),
        ],
        "conversions": [order("2026-06-02T05:00:00", "2026-06-02", "7", "2026-06-02T04:00:00")],
    }
    given = {entity: rows + june.get(entity, []) for entity, rows in GIVEN.items()}
    assert MISTAKES[name, mistake](given) != METRICS[name](given)
