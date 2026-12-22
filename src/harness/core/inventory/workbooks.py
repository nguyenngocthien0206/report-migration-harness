"""Link the workbooks of the estate to the export objects they read (SPEC 6.1).

Three kinds of evidence, strongest first:
- `query_text`: a connection or a Power Query names the object (confidence 1.0)
- `sheet_name`: a sheet has the name of the object (0.9)
- `column_set_match`: the pasted columns are nearly the result set of the object; the confidence
  is the share of common columns, and must be above `OVERLAP`
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from harness.core.inventory.estate import OVERLAP
from harness.core.sql.tsql import ModuleFacts

QUERY_TEXT, SHEET_NAME = 1.0, 0.9


@dataclass(frozen=True, slots=True)
class WorkbookFacts:
    """What the workbook extractor read of one file, for linking."""

    file: str
    sha256: str
    format: str
    modified_on: str | None
    vba_detected: bool
    logic_items: int
    texts: tuple[str, ...] = ()
    sheets: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()


def _columns(facts: ModuleFacts) -> set[str]:
    return {column.name.lower() for part in facts.result_sets for column in part.columns}


def _names(text: str, name: str) -> bool:
    return re.search(rf"(?<![\w$#@]){re.escape(name)}(?![\w$#@])", text, re.I) is not None


def link(workbook: WorkbookFacts, objects: Mapping[str, ModuleFacts]) -> list[dict[str, Any]]:
    """Return the objects that the workbook reads, the most certain first."""
    best: dict[str, tuple[float, str]] = {}

    def keep(name: str, confidence: float, method: str) -> None:
        if confidence > best.get(name, (0.0, ""))[0]:
            best[name] = (confidence, method)

    text = "\n".join(workbook.texts)
    for name, facts in objects.items():
        if text and _names(text, facts.name):
            database = facts.database or ""
            others = [o for o in objects.values() if o.name.lower() == facts.name.lower()]
            if len(others) == 1 or (database and _names(text, database)):
                keep(name, QUERY_TEXT, "query_text")
        if any(sheet.lower() == facts.name.lower() for sheet in workbook.sheets):
            keep(name, SHEET_NAME, "sheet_name")
    if not best and workbook.columns:
        pasted = {column.lower() for column in workbook.columns}
        scores = {}
        for name, facts in objects.items():
            shown = _columns(facts)
            if shown:
                scores[name] = len(pasted & shown) / len(pasted | shown)
        top = max(scores.values(), default=0.0)
        for name, score in scores.items():
            if score == top and score > OVERLAP:
                keep(name, round(score, 2), "column_set_match")
    ordered = sorted(best.items(), key=lambda item: (-item[1][0], item[0]))
    return [
        {"object": name, "method": method, "confidence": confidence}
        for name, (confidence, method) in ordered
    ]


def entries(
    workbooks: Iterable[WorkbookFacts], objects: Mapping[str, ModuleFacts]
) -> list[dict[str, Any]]:
    """Return the `workbooks` list of `inventory.yaml`, sorted by file."""
    return [
        {
            "file": item.file,
            "sha256": item.sha256,
            "format": item.format,
            "modified_on": item.modified_on,
            "vba_detected": item.vba_detected,
            "logic_items": item.logic_items,
            "links": link(item, objects),
        }
        for item in sorted(workbooks, key=lambda found: found.file)
    ]


def linked_to(workbooks: Sequence[Mapping[str, Any]], name: str) -> list[Mapping[str, Any]]:
    """Return the inventory entries of the workbooks that read the object."""
    return [
        item
        for item in workbooks
        if any(str(found["object"]).lower() == name.lower() for found in item.get("links", []))
    ]


def recently_modified(
    workbooks: Sequence[Mapping[str, Any]], as_of: dt.date, days: int
) -> list[Mapping[str, Any]]:
    """Return the workbooks modified in the `days` before `as_of`, or after it."""
    start = as_of - dt.timedelta(days=days)
    return [
        item
        for item in workbooks
        if item.get("modified_on") and dt.date.fromisoformat(str(item["modified_on"])) > start
    ]
