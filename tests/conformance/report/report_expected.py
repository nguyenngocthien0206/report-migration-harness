"""What `rpt.retail.every_block` must show, worked out by hand from the rows of `report_support`.

A place is written with its keys, `at(store="Hà Nội")`; the total over a field leaves the key out.
Ratios are fractions of the two sums, so no rounding of the code under test can hide in here.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from decimal import Decimal
from fractions import Fraction
from typing import Any

type Place = tuple[tuple[str, str], ...]
type Address = tuple[Place, str]

HN, DN, CT = "Hà Nội", "Đà Nẵng", "Cần Thơ"
JAN, FEB, MAR = "2026-01-31", "2026-02-28", "2026-03-31"
SHOP, ONLINE = "Cửa hàng", "Trực tuyến"

DEFAULT: dict[str, Any] = {}
# Another value for both parameters. It leaves out Cần Thơ and the negative row.
OTHER: dict[str, Any] = {"until": "2026-03-31", "min_quantity": 4}
CHOICES = {"default": DEFAULT, "other": OTHER}


def at(**keys: Any) -> Place:
    """The place of a cell."""
    return tuple(sorted((name, str(value)) for name, value in keys.items()))


def ratio(top: str, bottom: str) -> Fraction:
    """A quotient of two sums."""
    return Fraction(top) / Fraction(bottom)


def _by_store(rows: Mapping[Place, tuple[Any, Any, Any]]) -> dict[Address, Any]:
    names = ("revenue", "quantity", "margin")
    return {
        (place, name): value
        for place, values in rows.items()
        for name, value in zip(names, values, strict=True)
    }


def _table(*rows: tuple[Any, ...]) -> dict[Address, Any]:
    names = ("store", "sold_on", "channel", "quantity", "revenue")
    return {
        ((("#", str(number)),), name): value
        for number, row in enumerate(rows, 1)
        for name, value in zip(names, row, strict=True)
    }


def _one(name: str, value: Any) -> dict[Address, Any]:
    return {((), name): value}


def _by(field: str, name: str, values: Mapping[str, Any]) -> dict[Address, Any]:
    return {(at(**{field: key}), name): value for key, value in values.items()}


JAN_DAY, FEB_DAY, MAR_DAY = (dt.date.fromisoformat(day) for day in (JAN, FEB, MAR))

EXPECTED: dict[str, dict[str, dict[Address, Any]]] = {
    "default": {
        "overview/total_revenue": _one("revenue", Decimal("1150.25")),
        "overview/margin": _one("margin", ratio("1150.25", "860")),
        "overview/last_day": _one("sold_on", FEB_DAY),
        "overview/unsold": _one("quantity", None),
        "overview/by_store": _by_store(
            {
                at(store=CT, sold_on=FEB): (None, 0, None),
                at(store=HN, sold_on=JAN): (Decimal("1000.50"), 10, ratio("1000.50", "600")),
                at(store=HN, sold_on=FEB): (400, 4, ratio("400", "160")),
                at(store=DN, sold_on=JAN): (Decimal("-250.25"), 3, ratio("-250.25", "100")),
                at(store=CT): (None, 0, None),
                at(store=HN): (Decimal("1400.50"), 14, ratio("1400.50", "760")),
                at(store=DN): (Decimal("-250.25"), 3, ratio("-250.25", "100")),
                at(sold_on=JAN): (Decimal("750.25"), 13, ratio("750.25", "700")),
                at(sold_on=FEB): (400, 4, ratio("400", "160")),
                at(): (Decimal("1150.25"), 17, ratio("1150.25", "860")),
            }
        ),
        "overview/by_day": {
            (at(store=CT, sold_on=FEB), "revenue"): None,
            (at(store=HN, sold_on=JAN), "revenue"): Decimal("1000.50"),
            (at(store=HN, sold_on=FEB), "revenue"): 400,
            (at(store=DN, sold_on=JAN), "revenue"): Decimal("-250.25"),
        },
        "details/every_sale": _table(
            (HN, JAN_DAY, SHOP, 10, Decimal("1000.50")),
            (DN, JAN_DAY, SHOP, 3, Decimal("-250.25")),
            (CT, FEB_DAY, None, 0, None),
            (HN, FEB_DAY, ONLINE, 4, Decimal("400.00")),
        ),
        "details/empty_table": {},
        "details/empty_pivot": {},
        # Only the shop rows with more than 3 pieces: Hà Nội in January.
        "details/shops": {
            (at(store=HN), "revenue"): Decimal("1000.50"),
            (at(store=HN), "quantity"): 10,
            (at(store=HN), "cost"): 600,
            (at(store=HN), "channel"): 1,
        },
        "details/line": _by("store", "quantity", {CT: 0, HN: 14, DN: 3}),
        "details/area": _by(
            "store",
            "margin",
            {CT: None, HN: ratio("1400.50", "760"), DN: ratio("-250.25", "100")},
        ),
        "details/bar": _by("store", "quantity", {CT: 0, HN: 14, DN: 3}),
        "details/share": _by("store", "quantity", {CT: 0, HN: 14, DN: 3}),
        "details/points": _by("cost", "quantity", {"0": 0, "100": 3, "160": 4, "600": 10}),
    },
    "other": {
        "overview/total_revenue": _one("revenue", Decimal("512801400.62")),
        "overview/margin": _one("margin", ratio("512801400.62", "256400760.06")),
        "overview/last_day": _one("sold_on", MAR_DAY),
        "overview/unsold": _one("quantity", None),
        "overview/by_store": _by_store(
            {
                at(store=HN, sold_on=JAN): (Decimal("1000.50"), 10, ratio("1000.50", "600")),
                at(store=HN, sold_on=FEB): (400, 4, ratio("400", "160")),
                at(store=HN, sold_on=MAR): (0, 6, None),
                at(store=DN, sold_on=MAR): (Decimal("512800000.12"), 5, 2),
                at(store=HN): (Decimal("1400.50"), 20, ratio("1400.50", "760")),
                at(store=DN): (Decimal("512800000.12"), 5, 2),
                at(sold_on=JAN): (Decimal("1000.50"), 10, ratio("1000.50", "600")),
                at(sold_on=FEB): (400, 4, ratio("400", "160")),
                at(sold_on=MAR): (Decimal("512800000.12"), 11, 2),
                at(): (Decimal("512801400.62"), 25, ratio("512801400.62", "256400760.06")),
            }
        ),
        "overview/by_day": {
            (at(store=HN, sold_on=JAN), "revenue"): Decimal("1000.50"),
            (at(store=HN, sold_on=FEB), "revenue"): 400,
            (at(store=HN, sold_on=MAR), "revenue"): 0,
            (at(store=DN, sold_on=MAR), "revenue"): Decimal("512800000.12"),
        },
        "details/every_sale": _table(
            (HN, JAN_DAY, SHOP, 10, Decimal("1000.50")),
            (HN, FEB_DAY, ONLINE, 4, Decimal("400.00")),
            (HN, MAR_DAY, SHOP, 6, Decimal("0.00")),
            (DN, MAR_DAY, ONLINE, 5, Decimal("512800000.12")),
        ),
        "details/empty_table": {},
        "details/empty_pivot": {},
        "details/shops": {
            (at(store=HN), "revenue"): Decimal("500.25"),
            (at(store=HN), "quantity"): 10,
            (at(store=HN), "cost"): 0,
            (at(store=HN), "channel"): 2,
        },
        "details/line": _by("store", "quantity", {HN: 20, DN: 5}),
        "details/area": _by("store", "margin", {HN: ratio("1400.50", "760"), DN: 2}),
        "details/bar": _by("store", "quantity", {HN: 20, DN: 5}),
        "details/share": _by("store", "quantity", {HN: 20, DN: 5}),
        "details/points": _by("cost", "quantity", {"0": 6, "160": 4, "600": 10, "256400000.06": 5}),
    },
}


def _number(value: Any) -> Fraction | None:
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal | Fraction):
        return None
    return Fraction(value)


def equal(left: Any, right: Any) -> bool:
    """Numbers at 14 significant digits; a date also as the midnight that Excel makes of it."""
    first, second = _number(left), _number(right)
    if first is not None and second is not None:
        return abs(first - second) <= abs(second) * Fraction(1, 10**14)
    if isinstance(left, dt.datetime) and not isinstance(right, dt.datetime):
        left = left.date() if left.time() == dt.time() else left
    return bool(left == right)


def problems(found: Mapping[Any, Any], wanted: Mapping[Address, Any]) -> list[str]:
    """Every cell that differs. An empty cell and a missing one are the same."""
    return [
        f"{address}: {found.get(address)!r}, not {wanted.get(address)!r}"
        for address in sorted({*found, *wanted})
        if not equal(found.get(address), wanted.get(address))
    ]
