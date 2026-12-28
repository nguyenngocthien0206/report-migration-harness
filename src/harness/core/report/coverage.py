"""Which numbers of the old workbooks nobody compares (V14, Q-130).

Every workbook that the migration lists needs an entry of `report_parity`, and so do each of its
pivots, each formula column that no compared pivot reads, and the data of a chart without a pivot.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from harness.core.artifacts.migration import ReportParity
from harness.core.project import find


def source_file(bundle: Mapping[str, Any]) -> tuple[str, str]:
    """Return the path and the hash of the workbook that the bundle describes."""
    file = bundle.get("file") or {}
    original = file.get("converted_from") or file
    return str(original.get("path")), str(original.get("sha256"))


def uncovered(bundle: Mapping[str, Any], entries: Sequence[ReportParity]) -> Iterator[str]:
    """Yield what an old workbook shows and no entry compares, as text."""
    path, _ = source_file(bundle)
    mine = [entry for entry in entries if entry.workbook == path]
    if not mine:
        yield f"`{path}` has no entry in `report_parity`"
        return
    compared = {entry.pivot for entry in mine if entry.pivot}
    ranges = {(entry.range.sheet, name) for entry in mine if entry.range for name in _mapped(entry)}
    read: set[str] = set()
    for _, pivot in find(bundle, "pivots.*"):
        if pivot.get("name") not in compared:
            yield f"the pivot `{pivot.get('name')}` of `{path}` is not compared"
            continue
        read |= {*pivot.get("rows", []), *pivot.get("columns", [])}
        read |= {str(value.get("field")) for value in pivot.get("values", [])}
        for item in pivot.get("calculated_fields", []):
            words = set(re.findall(r"\w+", str(item.get("formula"))))
            read |= {name for name in _names(bundle) if set(name.split()) <= words}
    for _, formula in find(bundle, "formulas.*"):
        column, sheet = formula.get("added_column"), formula.get("sheet")
        if column in read or (sheet, column) in ranges:
            continue
        what = f"the formula column `{column}`" if column else f"the formula {formula['pattern']}"
        yield f"{what} on `{sheet}` of `{path}` is not compared"
    names = {pivot.get("name") for _, pivot in find(bundle, "pivots.*")}
    sheets = {sheet for sheet, _ in ranges}
    for _, chart in find(bundle, "charts.*"):
        source = str(chart.get("series_from"))
        sheet = source.rpartition("!")[0].strip("'")
        if source not in names and sheet not in sheets:
            yield f"the chart `{chart.get('title')}` of `{path}` shows `{source}`, not compared"


def _mapped(entry: ReportParity) -> list[str]:
    return [*entry.keys, *entry.values]


def _names(bundle: Mapping[str, Any]) -> list[str]:
    """Return the formula columns of the workbook."""
    return [str(name) for _, name in find(bundle, "formulas.*.added_column") if name]
