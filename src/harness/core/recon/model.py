"""What a reconciliation found: lines per partition and measure, with their bridge (SPEC 25)."""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from harness.core.parity.hints import MASK
from harness.core.parity.values import number_of

# A float carries noise far below any amount: values are compared with this many decimals.
DECIMALS = Decimal(1).scaleb(-6)
DIGITS = 12
EXACT = 24  # digits before the point that decimal arithmetic still takes as they are
MOVED = "The bridge takes rows away, and what that does to a value that is no number is unknown."
NO_NUMBER = "A value is no finite number, so both sides have to be the same."


def number(value: Any) -> Decimal | None:
    """Return a number as an exact decimal, None for what is no number."""
    found = number_of(value)
    if found is None or not found.is_finite():
        return None
    if isinstance(value, float) and found.adjusted() < DIGITS:
        return found.quantize(DECIMALS)
    return found


def settled(values: Sequence[Any]) -> tuple[list[Any], Decimal]:
    """Round the doubles among the values of one line to digits that do not depend on row order.

    A sum of doubles changes in its last digits when the rows come in another order. So a double
    keeps 12 digits, counted from the largest value of the line. Exact decimals stay as they are.
    The last two values are the ones that are compared. Return also how far the rounding can move
    their difference: half a step for each of the two that is a double.
    """
    numbers = [item for item in map(number_of, values) if item is not None and item.is_finite()]
    largest = max(map(abs, numbers), default=Decimal(0))
    before = largest.adjusted() + 1 if largest else 0
    places = min(8, max(0, DIGITS - max(0, before)))
    if before > EXACT:
        places = DIGITS - before  # whole numbers of this size have more digits than a decimal
    step = Decimal(1).scaleb(-places)
    found = [
        Decimal(repr(item)).quantize(step)
        if isinstance(item, float) and math.isfinite(item)
        else item
        for item in values
    ]
    return found, step / 2 * sum(isinstance(item, float) for item in values[-2:])


def text(value: Any) -> str | None:
    """Return a value as every output writes it: no exponent, no trailing zeros."""
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, dt.date | dt.datetime):
        return value.isoformat()
    found = number(value)
    if found is None:
        return str(value)
    plain = format(found, "f")
    plain = plain.rstrip("0").rstrip(".") if "." in plain else plain
    return "0" if plain in ("-0", "") else plain


@dataclass(frozen=True, slots=True)
class Contribution:
    """What one bridge item takes from or adds to the left side."""

    name: str
    amount: Decimal
    rows: int
    passed: bool = True


@dataclass(frozen=True, slots=True)
class Line:
    """One measure of one partition. `left` and `right` keep their values, or None."""

    partition: tuple[tuple[str, str | None], ...]
    measure: str
    left: Any
    right: Any
    passed: bool
    diff: Decimal | None = None
    unexplained: Decimal | None = None
    tolerance: Decimal = Decimal(0)
    relative: bool = False  # the tolerance is a share of `right`, so it shows what `right` is
    root_cause: str | None = None
    detail: str = ""
    bridge: tuple[Contribution, ...] = ()
    masked: bool = False
    masked_keys: frozenset[str] = frozenset()

    @property
    def place(self) -> dict[str, str | None]:
        """Return the partition as outputs show it."""
        return {
            name: MASK if name in self.masked_keys and value is not None else value
            for name, value in self.partition
        }

    def shown(self, value: Any) -> str | None:
        """Return a value of the line as outputs show it."""
        found = text(value)
        return MASK if self.masked and found is not None else found

    @property
    def fingerprint(self) -> str:
        """Tell this difference from another one without showing its values."""
        parts = [text(self.left), text(self.right), text(self.unexplained)]
        return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]

    def as_mapping(self) -> dict[str, Any]:
        """Return the line for JSON."""
        return {
            "partition": self.place,
            "measure": self.measure,
            "left": self.shown(self.left),
            "right": self.shown(self.right),
            "diff": self.shown(self.diff),
            "unexplained": self.shown(self.unexplained),
            "tolerance": self.shown(self.tolerance) if self.relative else text(self.tolerance),
            "passed": self.passed,
            "root_cause": self.root_cause,
            "detail": self.detail,
            "bridge": [
                {
                    "name": item.name,
                    "contribution": self.shown(item.amount),
                    "rows": item.rows,
                    "passed": item.passed,
                }
                for item in self.bridge
            ],
        }


@dataclass(slots=True)
class Result:
    """One reconciliation that ran."""

    id: str
    level: str
    severity: str
    owner: str
    lines: list[Line] = field(default_factory=list)
    descriptions: Mapping[str, str] = field(default_factory=dict)  # bridge item -> why
    warnings: list[str] = field(default_factory=list)

    @property
    def failed(self) -> list[Line]:
        """Return the lines outside their tolerance."""
        return [line for line in self.lines if not line.passed]

    @property
    def passed(self) -> bool:
        """Tell whether both sides tie out. Nothing compared is nothing proven."""
        return bool(self.lines) and not self.failed

    def as_mapping(self) -> dict[str, Any]:
        """Return the result for JSON: every line of L2 and L4, else only those that failed."""
        lines = self.lines if self.level in ("L2", "L4") else self.failed
        return {
            "id": self.id,
            "level": self.level,
            "severity": self.severity,
            "owner": self.owner,
            "passed": self.passed,
            "compared": len(self.lines),
            "failed": len(self.failed),
            "lines": [line.as_mapping() for line in lines],
            "bridge": dict(self.descriptions),
            "warnings": list(self.warnings),
        }


def compared(
    line: Line,
    rel_tolerance: Decimal = Decimal(0),
    *,
    emptied: bool = False,
    one_side: bool = False,
    slack: Decimal = Decimal(0),
) -> Line:
    """Return a line of numbers with its difference and whether it is within tolerance.

    A side without a value is `None`: the partition exists on one side only, which fails. With
    `emptied` the bridge takes away every row of the left side, so the right one has none.
    `one_side` says that a side has no rows of the partition, whatever its values are. `slack` is
    how far the rounding of doubles can move the difference, on top of the tolerance.
    """
    left, right = number(line.left), number(line.right)
    if any(
        value is not None and found is None
        for value, found in ((line.left, left), (line.right, right))
    ):
        return _same(line)
    moved = sum((item.amount for item in line.bridge), Decimal(0))
    zero = Decimal(0)
    diff = (right or zero) - (left or zero)
    unexplained = diff - moved
    allowed = max(line.tolerance, abs(rel_tolerance * (right or zero)))
    bridged = all(item.passed for item in line.bridge)
    alone = one_side or (
        (line.left is None) != (line.right is None) and not (emptied and line.right is None)
    )
    return replace(
        line,
        diff=diff,
        unexplained=unexplained,
        tolerance=allowed,
        relative=allowed > line.tolerance,
        passed=bridged and not alone and abs(unexplained) <= allowed + slack,
    )


def _same(line: Line) -> Line:
    """Compare what cannot be subtracted: a date, a text, or a number that is not finite."""
    finite = all(
        found is None or found.is_finite() for found in map(number_of, (line.left, line.right))
    )
    moved = any(item.rows for item in line.bridge)  # by how much, nobody can say
    passed = finite and not moved and type(line.left) is type(line.right)
    passed = passed and line.left == line.right
    return replace(line, passed=passed, detail="" if passed else MOVED if moved else NO_NUMBER)
