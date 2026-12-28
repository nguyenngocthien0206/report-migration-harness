"""L3b: the numbers users saw in a workbook against a block of the new report (SPEC 40.2, Q-130).

The saved values of a pivot or a range are compared, because those are what people read. Both ways
count: a row that only the new report shows is a difference too. A total that only the new report
shows is none.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.artifacts.migration import ReportParity
from harness.core.parity.hints import MASK
from harness.core.report.compute import key_text, same
from harness.core.report.conformance import cell_name
from harness.core.report.models import Place, View
from harness.core.workbook.recompute import Shown, number
from harness.errors import CheckFailedError

type Tolerance = tuple[Decimal, Decimal]  # absolute, relative
type Address = tuple[Place, str]


@dataclass(frozen=True, slots=True)
class Difference:
    """One number that differs, under the names of the new report."""

    address: Address
    old: Any
    new: Any

    def __str__(self) -> str:
        """Return the cell and both values."""
        return f"{cell_name(self.address)}: workbook {_text(self.old)}, report {_text(self.new)}"

    def masked(self, hidden: Set[str]) -> Difference:
        """Return the difference without the values of the hidden columns."""
        place, name = self.address
        shown = tuple((key, MASK if key in hidden else text) for key, text in place)
        if name in hidden:
            return Difference((shown, name), MASK, MASK)
        return Difference((shown, name), self.old, self.new)


@dataclass(slots=True)
class Comparison:
    """The result of one `report_parity` entry."""

    name: str
    compared: int = 0
    differences: list[Difference] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _text(value: Any) -> str:
    return "empty" if value is None or value == "" else key_text(value)


def pivot_cells(
    entry: ReportParity, shown: Sequence[Shown], hidden: Set[str] = frozenset()
) -> dict[Address, Any]:
    """Return the saved values of a pivot by their place in the new report.

    A pivot has a cell for every row and column, also where no record stands behind it, so an empty
    one is there without a value.
    """
    fields = {name for item in shown for name in item.keys}
    values = {item.field for item in shown}
    _check_names(entry, "key", fields, set(entry.keys))
    _check_names(entry, "value", values, set(entry.values))
    found: dict[Address, Any] = {}
    for item in shown:
        where = tuple(sorted((entry.keys[name], _day(value)) for name, value in item.keys.items()))
        address = (where, entry.values[item.field])
        if address in found:
            raise CheckFailedError(
                f"`report_parity` `{entry.name}`: the pivot shows `{item.field}` more than once at "
                f"{cell_name(address, hidden)}, so one of its numbers cannot be compared."
            )
        found[address] = item.saved
    return found


def _day(text: str) -> str:
    """Drop the midnight that a pivot item adds to a date."""
    return text.removesuffix("T00:00:00")


def _check_names(entry: ReportParity, what: str, there: set[str], mapped: set[str]) -> None:
    if there == mapped:
        return
    missing, unknown = sorted(there - mapped), sorted(mapped - there)
    problem = f"leaves out `{missing[0]}`" if missing else f"names `{unknown[0]}`, which is none"
    raise CheckFailedError(
        f"`report_parity` `{entry.name}`: the {what} fields of the pivot are "
        f"{', '.join(sorted(there)) or 'none'}, and the entry {problem}."
    )


def range_cells(
    entry: ReportParity, rows: Sequence[Sequence[Any]], hidden: Set[str] = frozenset()
) -> tuple[dict[Address, Any], list[str]]:
    """Return the saved values of a range by their place, and the columns nobody compares."""
    first = ["" if name is None else str(name) for name in rows[0]] if rows else []
    header = [name for name in first if name]
    mapped = {**entry.keys, **entry.values}
    if unknown := sorted(set(mapped) - set(header)):
        raise CheckFailedError(
            f"`report_parity` `{entry.name}`: the range has no column `{unknown[0]}`. Its first "
            f"row holds {', '.join(header) or 'nothing'}."
        )
    at = {name: first.index(name) for name in mapped}
    found: dict[Address, Any] = {}
    for row in rows[1:]:
        if all(value is None for value in row):
            continue
        where = tuple(sorted((new, key_text(row[at[old]])) for old, new in entry.keys.items()))
        for old, new in entry.values.items():
            if (where, new) in found:
                raise CheckFailedError(
                    f"`report_parity` `{entry.name}`: two rows of the range share "
                    f"{cell_name((where, new), hidden)}. Add a key."
                )
            found[(where, new)] = row[at[old]]
    return found, [name for name in header if name not in mapped]


def report_cells(
    entry: ReportParity, view: View, hidden: Set[str] = frozenset()
) -> dict[Address, Any]:
    """Return the values of the block by the keys of the entry.

    A key that the old report did not have, such as the name next to a code, may go away only when
    no two cells fall together.
    """
    keys, values = set(entry.keys.values()), set(entry.values.values())
    there = set(view.row_fields) | set(view.column_fields)
    fields = set(view.fields)
    if view.type == "table":
        there = fields
    if unknown := sorted((keys - there) | (values - fields)):
        raise CheckFailedError(
            f"`report_parity` `{entry.name}`: the block `{view.block}` does not show "
            f"`{unknown[0]}`."
        )
    cells = _table(view, keys, hidden) if view.type == "table" else view.cells
    found: dict[Address, Any] = {}
    for (place, name), value in cells.items():
        if name not in values:
            continue
        address = (tuple((key, text) for key, text in place if key in keys), name)
        if address in found:
            raise CheckFailedError(
                f"`report_parity` `{entry.name}`: `{view.block}` has more than one row for "
                f"{cell_name(address, hidden)}, so it is finer than the workbook."
            )
        found[address] = value
    return found


def _table(view: View, keys: set[str], hidden: Set[str]) -> dict[Address, Any]:
    """Name the rows of a table by their keys instead of their numbers."""
    rows: dict[Place, dict[str, Any]] = {}
    for (place, name), value in view.cells.items():
        rows.setdefault(place, {})[name] = value
    found: dict[Address, Any] = {}
    for number_of_row, row in rows.items():
        where = tuple(sorted((key, key_text(row[key])) for key in keys))
        for name, value in row.items():
            if (where, name) in found:
                raise CheckFailedError(
                    f"`{view.block}`: row {number_of_row[0][1]} repeats "
                    f"{cell_name((where, name), hidden)}."
                )
            found[(where, name)] = value
    return found


def compare(
    entry: ReportParity,
    old: Mapping[Address, Any],
    new: Mapping[Address, Any],
    tolerances: Mapping[str, Tolerance],
) -> Comparison:
    """Compare every value on both sides. `tolerances` are those of the signed parity spec."""
    result = Comparison(entry.name)
    keys = set(entry.keys.values())
    for address in sorted({*old, *new}):
        place, name = address
        if address not in old and {key for key, _ in place} != keys:
            continue  # a total that the workbook does not show
        left, right = old.get(address), new.get(address)
        if entry.pivot is not None and address in old and _empty(left) and right is None:
            continue  # no record stood behind the cell, and nobody saw a number there
        result.compared += 1
        gone = (address in old) != (address in new) and not _row_there(
            place, new if address in old else old
        )
        if gone or not _close(left, right, tolerances.get(name)):
            result.differences.append(Difference(address, left, right))
    return result


def _empty(value: Any) -> bool:
    return value is None or value == ""


def _row_there(place: Place, side: Mapping[Address, Any]) -> bool:
    """Tell whether the other side shows anything at the place, so that a cell is only empty."""
    return any(where == place for where, _ in side)


def _close(old: Any, new: Any, tolerance: Tolerance | None) -> bool:
    if same(old, new):
        return True
    left, right = number(old), number(new)
    if left is None or right is None or tolerance is None:
        return False
    absolute, relative = tolerance
    return abs(left - right) <= max(absolute, relative * max(abs(left), abs(right)))
