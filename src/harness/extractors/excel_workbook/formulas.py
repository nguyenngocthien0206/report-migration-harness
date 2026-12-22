"""Group the formulas of a workbook by their R1C1 pattern (SPEC 5.4.1).

Two cells share a pattern when their formulas are the same once every relative reference is
written as an offset from the cell, as Excel's R1C1 notation does. Structured references stay as
they are, with `tbl[[#This Row],[X]]` written `tbl[@X]`, the form Excel shows.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string, get_column_letter

LOOKUPS = frozenset(
    {"VLOOKUP", "HLOOKUP", "XLOOKUP", "LOOKUP", "INDEX", "MATCH", "XMATCH", "SUMIF", "SUMIFS"}
    | {"COUNTIF", "COUNTIFS", "AVERAGEIF", "AVERAGEIFS", "INDIRECT", "OFFSET"}
)
TOTALS = frozenset({"SUM", "SUBTOTAL", "AVERAGE", "COUNT", "COUNTA", "MIN", "MAX", "AGGREGATE"})
_CELL = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$")
_COLUMN = re.compile(r"^(\$?)([A-Za-z]{1,3})$")
_ROW = re.compile(r"^(\$?)(\d+)$")
_THIS_ROW = re.compile(r"\[\[#This Row\],\s*(\[[^\]]+\])\]", re.I)
_SHORT_ROW = re.compile(r"\[@\[?([^\]]+?)\]?\]")

type Cell = tuple[str, str, str]  # sheet, coordinate, formula


def _split_sheet(reference: str) -> tuple[str, str]:
    """Return the sheet part (with its `!`) and the address of a reference."""
    quoted = False
    for at in range(len(reference) - 1, -1, -1):
        character = reference[at]
        if character == "'":
            quoted = not quoted
        elif character == "!" and not quoted:
            return reference[: at + 1], reference[at + 1 :]
    return "", reference


def _offset(absolute: str, number: int, base: int, letter: str) -> str:
    if absolute:
        return f"{letter}{number}"
    return f"{letter}[{number - base}]" if number != base else letter


def _r1c1_part(part: str, row: int, column: int) -> str:
    if found := _CELL.match(part):
        target_row, target_column = int(found[4]), column_index_from_string(found[2].upper())
        return _offset(found[3], target_row, row, "R") + _offset(
            found[1], target_column, column, "C"
        )
    if found := _COLUMN.match(part):
        return _offset(found[1], column_index_from_string(found[2].upper()), column, "C")
    if found := _ROW.match(part):
        return _offset(found[1], int(found[2]), row, "R")
    return part


def structured(reference: str) -> str:
    """Write `[[#This Row],[X]]` the way Excel shows it, `[@X]`."""

    def short(found: re.Match[str]) -> str:
        name = found[1][1:-1]
        return f"[@{name}]" if re.fullmatch(r"\w+", name) else f"[@[{name}]]"

    return _THIS_ROW.sub(short, reference)


def _reference(value: str, row: int, column: int) -> str:
    if "[" in value:
        return structured(value)
    sheet, address = _split_sheet(value)
    parts = address.split(":")
    if not all(_CELL.match(p) or _COLUMN.match(p) or _ROW.match(p) for p in parts):
        return value  # a defined name, or an error such as #REF!
    return sheet + ":".join(_r1c1_part(part, row, column) for part in parts)


_LOGICAL = re.compile(r"(?<![\w.])(TRUE|FALSE)\(\)", re.I)


def _tokens(formula: str) -> list[Token]:
    """Return the tokens. `FALSE()` is `FALSE`: LibreOffice writes the function form."""
    try:
        return list(Tokenizer(_LOGICAL.sub(r"\1", formula)).items)
    except Exception:  # the tokenizer raises plain errors on odd text
        return []


def to_r1c1(formula: str, cell: str) -> str:
    """Return the formula with its A1 references written relative to `cell` in R1C1."""
    letters, row = coordinate_from_string(cell)
    column = column_index_from_string(letters)
    tokens = _tokens(formula)
    if not tokens:
        return formula
    text = []
    for token in tokens:
        if token.type == Token.OPERAND and token.subtype == Token.RANGE:
            text.append(_reference(token.value, row, column))
        else:
            text.append(token.value)
    return "=" + "".join(text)


def functions(formula: str) -> list[str]:
    """Return the functions that the formula calls, sorted."""
    found = {
        token.value[:-1].upper().removeprefix("_XLFN.").removeprefix("_XLWS.")
        for token in _tokens(formula)
        if token.type == Token.FUNC and token.subtype == Token.OPEN
    }
    return sorted(found)


def references(formula: str) -> list[str]:
    """Return the ranges that the formula reads, as written, with `tbl[@X]` as `tbl[X]`."""
    found = []
    for token in _tokens(formula):
        if token.type == Token.OPERAND and token.subtype == Token.RANGE:
            value = _SHORT_ROW.sub(lambda match: f"[{match[1]}]", structured(token.value))
            if value not in found:
                found.append(value)
    return found


def sheets_read(formula: str) -> set[str]:
    """Return the names of the other sheets that the formula reads."""
    names = set()
    for value in references(formula):
        sheet, _ = _split_sheet(value)
        if sheet:
            names.add(sheet[:-1].strip("'").replace("''", "'"))
    return names


def _computes(formula: str) -> bool:
    """Tell whether the formula computes a value from cells, other than a plain total."""
    tokens = _tokens(formula)
    reads = any(t.type == Token.OPERAND and t.subtype == Token.RANGE for t in tokens)
    operators = any(t.type in (Token.OP_IN, Token.OP_PRE, Token.OP_POST) for t in tokens)
    called = set(functions(formula))
    return reads and (operators or bool(called - TOTALS))


def cells_text(coordinates: Iterable[str]) -> str:
    """Return the cells as ranges, one per run of rows in a column, such as `E2:E19`."""
    rows_of: dict[int, list[int]] = defaultdict(list)
    for coordinate in coordinates:
        letters, row = coordinate_from_string(coordinate)
        rows_of[column_index_from_string(letters)].append(row)
    parts = []
    for column in sorted(rows_of):
        letter, rows = get_column_letter(column), sorted(rows_of[column])
        start = previous = rows[0]
        for row in [*rows[1:], None]:
            if row is not None and row == previous + 1:
                previous = row
                continue
            parts.append(
                f"{letter}{start}" if start == previous else f"{letter}{start}:{letter}{previous}"
            )
            if row is not None:
                start = previous = row
    return ",".join(parts)


def patterns(
    cells: Sequence[Cell], manual: Iterable[str], headers: Mapping[tuple[str, str], str]
) -> list[dict[str, Any]]:
    """Return the formula patterns, in the order of their first cell.

    `manual` names the sheets maintained by hand: a lookup into one is hidden reference data.
    `headers` gives the column header above a cell, by sheet and column letter: a pattern that
    fills a column under a header adds that column.
    """
    hand = set(manual)
    groups: dict[tuple[str, str], list[Cell]] = {}
    for cell in cells:
        sheet, coordinate, formula = cell
        groups.setdefault((sheet, to_r1c1(formula, coordinate)), []).append(cell)
    found = []
    for (sheet, pattern), members in groups.items():
        first = members[0][2]
        called = functions(first)
        flags = []
        if _computes(first):
            flags.append("business_logic_candidate")
        if LOOKUPS & set(called) and sheets_read(first) & hand:
            flags.append("hidden_reference_data")
        letters = {coordinate_from_string(member[1])[0] for member in members}
        column = headers.get((sheet, letters.pop())) if len(letters) == 1 else None
        found.append(
            {
                "pattern": pattern,
                "sheet": sheet,
                "cells": cells_text(member[1] for member in members),
                "added_column": column,
                "references": references(first),
                "functions": called,
                "flags": flags,
            }
        )
    return found
