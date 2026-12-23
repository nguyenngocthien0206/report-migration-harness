"""Helpers of the tests of `parity` (SPEC 5.8, 11.1, Appendix D).

The comparison is driven through `compare_case` with small synthetic result sets. Column names
follow RET-001: the oracle speaks `ReportMonth`, `Region`, `NetRevenueRaw`, `OrderCount`; the mart
speaks `report_month`, `region`, `net_revenue`, `order_count`. Expectations come from SPEC 11.1
and Appendix D, never from the code under test.

Where the interface leaves a name open (the measure part of `<measure>_legacy` in a diff row, and
the key names of a diff row), the helpers accept the legacy and the target name alike.
"""

from __future__ import annotations

import copy
import csv
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from harness.core.artifacts.migration import AcceptedDifference, Parity
from harness.core.parity.compare import CaseResult, Side, compare_case

ROOT = Path(__file__).resolve().parents[2]
LEGACY_GOLDEN = ROOT / "tests" / "golden" / "legacy" / "RET-001"

LEGACY_COLUMNS = ("ReportMonth", "Region", "NetRevenueRaw", "OrderCount")
TARGET_COLUMNS = ("report_month", "region", "net_revenue", "order_count")
# legacy name -> target name, for keys, measures and attributes alike
NAMES = dict(zip(LEGACY_COLUMNS, TARGET_COLUMNS, strict=True)) | {"RegionName": "region_name"}

# Appendix D categories in the order the hints try them; first match wins.
CATEGORIES = (
    "grain",
    "binding",
    "time",
    "units_currency",
    "rounding",
    "nulls",
    "reference_data",
    "filters",
)
STATUSES = frozenset({"missing_in_target", "missing_in_legacy", "measure_mismatch", "accepted"})

BASE: dict[str, Any] = {
    "profile": "core/financial_amounts",
    "keys": {"ReportMonth": "report_month", "Region": "region"},
    "measures": {
        "NetRevenueRaw": {
            "column": "net_revenue",
            "abs_tolerance": 1,
            "reason": "Rounding to the smallest currency unit (synthetic test spec).",
        },
        "OrderCount": {"column": "order_count"},
    },
    "attributes": {},
    "normalize": {
        "trim_strings": False,
        "case_insensitive_keys": False,
        "null_equals_empty": False,
    },
    "cases": [
        {"name": "h1_2026", "legacy_params": {}},
        {"name": "feb_boundary", "legacy_params": {}},
    ],
    "max_key_mismatch": 0,
    "max_rows": 200000,
    "fail_on_total": False,
}

type Row = tuple[Any, ...]


def merge(base: Mapping[str, Any], change: Mapping[str, Any]) -> dict[str, Any]:
    """Deep-merge plain data; a mapping merges, anything else replaces."""
    out = copy.deepcopy(dict(base))
    for key, value in change.items():
        if isinstance(value, Mapping) and isinstance(out.get(key), Mapping):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


REPLACED = ("keys", "attributes")  # name maps are replaced, not merged


def spec(**change: Any) -> Parity:
    """The RET-001-like parity spec, already merged with its profile, with some changes."""
    data = merge(BASE, {k: v for k, v in change.items() if k not in REPLACED})
    data |= {k: copy.deepcopy(v) for k, v in change.items() if k in REPLACED}
    return Parity.model_validate(data)


def tolerance(abs_tolerance: float = 0, rel_tolerance: float = 0, **change: Any) -> Parity:
    """A spec whose net revenue has the given tolerances (and a reason)."""
    measure = {
        "column": "net_revenue",
        "abs_tolerance": abs_tolerance,
        "rel_tolerance": rel_tolerance,
        "reason": "Synthetic tolerance under test.",
    }
    data = merge(BASE, change)
    data["measures"]["NetRevenueRaw"] = measure
    return Parity.model_validate(data)


def legacy(*rows: Row, columns: Sequence[str] = LEGACY_COLUMNS) -> Side:
    """The oracle side."""
    return Side(columns=tuple(columns), rows=tuple(tuple(row) for row in rows))


def target(*rows: Row, columns: Sequence[str] = TARGET_COLUMNS) -> Side:
    """The mart side."""
    return Side(columns=tuple(columns), rows=tuple(tuple(row) for row in rows))


FEB: tuple[Row, ...] = (
    ("2026-02", "DN", Decimal("120450000"), 51),
    ("2026-02", "HCM", Decimal("512800000"), 173),
    ("2026-02", "HN", Decimal("301250000"), 116),
)


def run(
    parity: Parity,
    left: Side,
    right: Side,
    accepted: Sequence[AcceptedDifference] = (),
    *,
    case: str = "feb_boundary",
    binding_diverged: bool = False,
) -> CaseResult:
    """Compare one case."""
    return compare_case(parity, case, left, right, accepted, binding_diverged=binding_diverged)


def errors(result: CaseResult) -> list[Any]:
    """Failing findings."""
    return [f for f in result.findings if f.severity == "error"]


def rules(result: CaseResult) -> set[str]:
    """Rules of the failing findings."""
    return {f.rule for f in errors(result)}


def categories(result: CaseResult) -> set[str]:
    """Appendix D categories named by the failing findings."""
    return {
        rule.removeprefix("V9/")
        for rule in rules(result)
        if rule.startswith("V9/") and rule.removeprefix("V9/") in CATEGORIES
    }


def show(result: CaseResult) -> str:
    """A result for an assertion message."""
    lines = [f"passed={result.passed} counts={counts(result)}"]
    lines += [f"  {f.rule} {f.severity}: {f.message} | hint: {f.hint}" for f in result.findings]
    lines += [f"  diff {diff}" for diff in result.diffs]
    return "\n".join(lines)


def counts(result: CaseResult) -> dict[str, int]:
    """The counts that evidence carries (`ParityResult`)."""
    names = (
        "legacy_rows",
        "target_rows",
        "matched",
        "missing_in_target",
        "missing_in_legacy",
        "measure_failures",
        "accepted_applied",
    )
    return {name: int(getattr(result, name)) for name in names}


def number(value: Any) -> Decimal | None:
    """A value as a Decimal, so that 1, 1.0 and Decimal('1.00') compare equal."""
    return None if value is None else Decimal(str(value))


def diff_value(diff: Mapping[str, Any], measure: str, side: str) -> Any:
    """`<measure>_legacy` or `<measure>_target` of a diff row, by legacy or target name."""
    for name in (measure, NAMES.get(measure, measure)):
        if f"{name}_{side}" in diff:
            return diff[f"{name}_{side}"]
    raise AssertionError(f"no {measure}_{side} in {dict(diff)}")


def key_value(diff: Mapping[str, Any], key: str) -> Any:
    """A key value of a diff row, by legacy or target name."""
    for name in (NAMES.get(key, key), key):
        if name in diff:
            return diff[name]
    raise AssertionError(f"no key {key} in {dict(diff)}")


def diff_at(result: CaseResult, **key: Any) -> dict[str, Any]:
    """The only diff row of a key, given by legacy key names."""
    found = [
        dict(diff)
        for diff in result.diffs
        if all(key_value(diff, name) == value for name, value in key.items())
    ]
    assert len(found) == 1, f"{len(found)} diff rows for {key}:\n{show(result)}"
    return found[0]


def accepted(
    measure: str = "NetRevenueRaw",
    *,
    case: str = "feb_boundary",
    key: Mapping[str, Any] | None = None,
    expected: Mapping[str, Any] | None = None,
) -> AcceptedDifference:
    """An accepted difference; keys and measure by their legacy names, like the parity block."""
    data: dict[str, Any] = {
        "case": case,
        "key": dict(key or {"ReportMonth": "2026-02", "Region": "HN"}),
        "measure": measure,
        "reason": "Synthetic: the legacy double-counted one order (proof in analysis.md).",
        "approved_by": "retail-owner@example.com",
        "approved_on": "2026-12-23",
    }
    if expected is not None:
        data["expected"] = dict(expected)
    return AcceptedDifference.model_validate(data)


def golden_rows(case: str) -> tuple[Row, ...]:
    """The RET-001 oracle of a case after `legacy_expr: round(NetRevenueRaw, 0)`.

    `<case>.report.csv` holds the Excel ROUND column, which is what the legacy side compares.
    """
    path = LEGACY_GOLDEN / f"{case}.report.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        found = [
            (row["ReportMonth"], row["Region"], Decimal(row["NetRevenue"]), int(row["OrderCount"]))
            for row in csv.DictReader(stream)
        ]
    return tuple(sorted(found))


def replace_measure(rows: Iterable[Row], values: Mapping[tuple[str, str], Any]) -> list[Row]:
    """Rows with the net revenue of some keys replaced."""
    return [
        (month, region, values.get((month, region), revenue), count)
        for month, region, revenue, count in rows
    ]
