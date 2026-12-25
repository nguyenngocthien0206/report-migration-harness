"""A synthetic pack that adds money: what the tests of `currency` in a metric share.

`money_pack` is the pack `sample` whose entity has a currency column and whose metric adds money.
A test breaks one thing and expects the finding of that thing alone.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from harness.interfaces import Finding
from packs_support import (
    FIXTURES,
    METRIC,
    PACK,
    REFERENCE,
    SAMPLE,
    add_sample,
    expect,
    lint_findings,
    located,
)

RULE = "PCK-001"
DAY = "2026-01-05"
COLUMN = {"column": "currency_code"}
VND = {"const": "VND"}
USD = {"const": "USD"}
CASES = ("basic", "boundary", "empty_day")
RATIO = {"numerator": "widget_total", "denominator": "widget_count"}
COUNT = {"measure": {"agg": "count", "expr": "amount"}}
BUILT: dict[str, dict[str, Any]] = {
    "ratio": RATIO,
    "derived": {"expression": "widget_total / widget_count"},
}


def edit(root: Path, path: str, change: Any) -> None:
    """Change a YAML file: `change(data)`."""
    yaml = YAML()
    file = root / path
    data = yaml.load(file.read_text(encoding="utf-8"))
    change(data)
    with file.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def dump(root: Path, path: str, data: Any) -> None:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", encoding="utf-8") as stream:
        YAML().dump(data, stream)


def fixture(*rows: dict[str, Any]) -> dict[str, Any]:
    """A fixture over `widgets`. Lint reads its inputs only."""
    return {
        "description": "Synthetic case.",
        "inputs": {"widgets": [{"event_date": DAY, **row} for row in rows]},
        "expected": [],
        "tolerance": {"abs": 0},
    }


def set_fixture(root: Path, case: str, *rows: dict[str, Any]) -> None:
    dump(root, f"{FIXTURES}/{case}.yaml", fixture(*rows))


def money(**fields: Any) -> Any:
    """Make `widget_total` a metric in money; a None field is removed."""

    def change(data: Any) -> None:
        data.update({"unit": "currency", **fields})
        for name in [name for name, value in fields.items() if value is None]:
            del data[name]

    return change


def money_pack(project: Path) -> Path:
    """The pack `sample` whose entity has a currency column and whose metric adds money."""
    add_sample(project)

    def column(data: Any) -> None:
        data["schema"][0]["properties"].append(
            {"name": "currency_code", "logicalType": "string", "required": True}
        )

    edit(project, REFERENCE, column)
    set_fixture(project, "basic", *({"amount": n, "currency_code": "VND"} for n in (2, 3)))
    set_fixture(project, "boundary", {"amount": 0, "currency_code": "VND"})
    edit(project, METRIC, money(currency=COLUMN))
    return project


def add_metric(root: Path, name: str, kind: str, **fields: Any) -> str:
    """Add a metric with three fixtures of its own to the pack; return its path."""
    data: dict[str, Any] = {
        "id": name,
        "version": "1.0.0",
        "type": kind,
        "name_en": name,
        "name_vi": name,
        "description_en": f"Synthetic {name}.",
        "description_vi": f"Tổng hợp {name}.",
        "time_dimension": "event_date",
        "grain": "day",
        "unit": "count",
        "edge_cases": ["None."],
        "fixtures": [f"fixtures/{name}/{case}.yaml" for case in CASES],
        "synonyms_en": [name],
        "synonyms_vi": [name],
        "owner_sme": "sample-sme@example.com",
    }
    if kind in ("simple", "cumulative"):
        data |= {"entity": "widgets", "measure": {"agg": "sum", "expr": "amount"}}
    path = f"{SAMPLE}/metrics/{name}.yaml"
    dump(root, path, data | fields)
    for case in CASES:
        row = {"amount": 1, "currency_code": "VND"}
        dump(root, f"{SAMPLE}/metrics/fixtures/{name}/{case}.yaml", fixture(row))
    edit(root, PACK, lambda pack: pack["provides"]["metrics"].append(name))
    return path


def refused(root: Path, path: str = METRIC, *texts: str) -> list[Finding]:
    """The metric has a PCK-001 finding, and nothing else in the pack has any finding."""
    found = expect(root, path, RULE, *texts)
    others = [f for f in lint_findings(root) if f not in located(lint_findings(root), path, RULE)]
    assert others == [], others
    return found
