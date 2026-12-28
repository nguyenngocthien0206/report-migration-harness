"""Which numbers of the old workbooks nobody compares (V14, Q-130).

Every workbook that the migration lists needs an entry of `report_parity`, and so do each of its
pivots, each formula column that no compared pivot reads, and the columns that a chart draws without
a pivot.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from harness.core.artifacts.migration import ReportParity
from harness.core.project import find

AREA = re.compile(r"([A-Z]+)([0-9]+)(?::([A-Z]+)([0-9]+))?")


def source_file(bundle: Mapping[str, Any]) -> tuple[str, str]:
    """Return the path and the hash of the workbook that the bundle describes."""
    file = bundle.get("file") or {}
    original = file.get("converted_from") or file
    return str(original.get("path")), str(original.get("sha256"))


def uncovered(
    bundle: Mapping[str, Any],
    entries: Sequence[ReportParity],
    header: Callable[[ReportParity], Mapping[int, str]] = lambda entry: {},
) -> Iterator[str]:
    """Yield what an old workbook shows and no entry compares, as text.

    `header` gives the column names of a range by their number on the sheet; it is asked only for a
    chart that draws cells and no pivot.
    """
    path, _ = source_file(bundle)
    mine = [entry for entry in entries if entry.workbook == path]
    if not mine:
        yield f"`{path}` has no entry in `report_parity`"
        return
    pivots = [pivot for _, pivot in find(bundle, "pivots.*")]
    names = [pivot.get("name") for pivot in pivots]
    read: set[tuple[str | None, str]] = {
        (entry.range.sheet, name) for entry in mine if entry.range for name in _mapped(entry)
    }
    for pivot in pivots:
        name, sheet = pivot.get("name"), pivot.get("sheet")
        sheets = {entry.sheet for entry in mine if entry.pivot == name}
        if sheet not in sheets and (None not in sheets or names.count(name) > 1):
            yield f"the pivot `{name}` on `{sheet}` of `{path}` is not compared"
            continue
        source = _sheet_of(bundle, str(pivot.get("cache_source")))
        read |= {(source, column) for column in _read_by(pivot, bundle, source)}
    for _, formula in find(bundle, "formulas.*"):
        column, sheet = formula.get("added_column"), formula.get("sheet")
        if (sheet, column) in read:
            continue
        what = f"the formula column `{column}`" if column else f"the formula {formula['pattern']}"
        yield f"{what} on `{sheet}` of `{path}` is not compared"
    for _, chart in find(bundle, "charts.*"):
        drawn = str(chart.get("series_from"))
        if drawn not in names and not _drawn(drawn, mine, header):
            yield f"the chart `{chart.get('title')}` of `{path}` shows `{drawn}`, not compared"


def _mapped(entry: ReportParity) -> list[str]:
    return [*entry.keys, *entry.values]


def _read_by(pivot: Mapping[str, Any], bundle: Mapping[str, Any], sheet: str | None) -> set[str]:
    """Return the columns that a pivot shows, also through its calculated fields."""
    found = {*pivot.get("rows", []), *pivot.get("columns", [])}
    found |= {str(value.get("field")) for value in pivot.get("values", [])}
    added = {
        str(formula["added_column"])
        for _, formula in find(bundle, "formulas.*")
        if formula.get("added_column") and formula.get("sheet") == sheet
    }
    for item in pivot.get("calculated_fields", []):
        words = set(re.findall(r"\w+", str(item.get("formula"))))
        found |= {name for name in added if set(name.split()) <= words}
    return found


def _sheet_of(bundle: Mapping[str, Any], source: str) -> str | None:
    """Return the sheet of a pivot source, which is a table, a named range or an address."""
    for _, sheet in find(bundle, "sheets.*"):
        named = [*(sheet.get("tables") or []), *(sheet.get("named_ranges") or [])]
        if source in {item.get("name") for item in named}:
            return str(sheet.get("name"))
    return split_address(source)[0]


def split_address(text: str) -> tuple[str | None, tuple[int, int, int, int] | None]:
    """Return the sheet of an address and its first column and row, last column and row."""
    sheet, _, area = text.rpartition("!")
    found = AREA.fullmatch(area.replace("$", ""))
    if found is None:
        return None, None
    left, top = _number(found[1]), int(found[2])
    right, bottom = (_number(found[3]), int(found[4])) if found[3] else (left, top)
    name = sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet
    return name or None, (left, top, right, bottom)


def column_letters(number: int) -> str:
    """Return the letters of a column by its number on the sheet, from 1."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def _number(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def _drawn(
    source: str,
    entries: Sequence[ReportParity],
    header: Callable[[ReportParity], Mapping[int, str]],
) -> bool:
    """Tell whether entries compare every column that a chart draws."""
    sheet, area = split_address(source)
    if area is None:
        return False
    compared = {
        column
        for entry in entries
        if entry.range is not None and entry.range.sheet == sheet
        for column, name in header(entry).items()
        if name in entry.values
    }
    return set(range(area[0], area[2] + 1)) <= compared
