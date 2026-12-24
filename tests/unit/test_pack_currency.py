"""PCK-001 for money (Q-051, D-038): every monetary measure of a pack has a known currency.

SPEC 15.4: "Every monetary measure in a pack carries a currency column or a declared constant
currency", and "mixing currencies without conversion fails PCK rules". The synthetic pack `sample`
gets an entity with a currency column; every rule has a passing and a failing case, and each
failing case breaks one thing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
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


@pytest.fixture
def root(project: Path) -> Path:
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


# --- simple and cumulative metrics name the currency ----------------------------------------------


@pytest.mark.parametrize("kind", ["simple", "cumulative"])
@pytest.mark.parametrize("currency", [COLUMN, VND], ids=["column", "const"])
def test_money_with_a_currency_column_or_a_constant_passes(
    root: Path, kind: str, currency: dict[str, str]
) -> None:
    edit(root, METRIC, money(type=kind, currency=currency))
    assert lint_findings(root) == []


@pytest.mark.parametrize("kind", ["simple", "cumulative"])
def test_money_without_a_currency_is_refused(root: Path, kind: str) -> None:
    edit(root, METRIC, money(type=kind, currency=None))
    refused(root, METRIC, "currency")


@pytest.mark.parametrize("kind", ["simple", "cumulative"])
@pytest.mark.parametrize("currency", [COLUMN, VND], ids=["column", "const"])
def test_a_currency_on_a_metric_that_is_no_money_is_refused(
    root: Path, kind: str, currency: dict[str, str]
) -> None:
    edit(root, METRIC, money(type=kind, unit="count", currency=currency))
    refused(root, METRIC, "currency", "count")


def test_the_currency_column_must_exist_in_the_entity(root: Path) -> None:
    edit(root, METRIC, money(currency={"column": "currency_of_sale"}))
    refused(root, METRIC, "currency_of_sale", "widgets")


@pytest.mark.parametrize("column", ["amount", "event_date"])
def test_the_currency_column_must_be_a_string(root: Path, column: str) -> None:
    edit(root, METRIC, money(currency={"column": column}))
    refused(root, METRIC, column, "string")


@pytest.mark.parametrize(
    "currency",
    [
        {},
        {"column": "currency_code", "const": "VND"},
        {"const": "vnd"},
        {"const": "VN"},
        {"const": "VNDX"},
        {"const": 704},
        {"code": "VND"},
        "VND",
    ],
    ids=str,
)
def test_a_currency_is_exactly_one_column_or_one_code_of_three_capitals(
    root: Path, currency: Any
) -> None:
    edit(root, METRIC, money(currency=currency))
    errors = [f for f in lint_findings(root) if f.severity == "error"]
    assert errors, "the metric is not valid"
    assert {f.location.partition(":")[0] for f in errors} == {METRIC}, errors


# --- one currency per fixture ---------------------------------------------------------------------


def test_a_fixture_that_mixes_currencies_is_refused_and_named(root: Path) -> None:
    set_fixture(
        root,
        "basic",
        {"amount": 2, "currency_code": "VND"},
        {"amount": 3, "currency_code": "USD"},
    )
    found = refused(root, METRIC, "basic")
    assert not [f for f in found if "boundary" in f.message], "only the mixed fixture is named"


@pytest.mark.parametrize("row", [{"amount": 3, "currency_code": None}, {"amount": 3}], ids=str)
def test_a_fixture_row_without_a_currency_is_refused(root: Path, row: dict[str, Any]) -> None:
    set_fixture(root, "basic", {"amount": 2, "currency_code": "VND"}, row)
    refused(root, METRIC, "basic")


def test_a_fixture_whose_every_row_has_no_currency_is_refused(root: Path) -> None:
    """All the same, but null: nobody knows what was added."""
    set_fixture(root, "boundary", {"amount": 2, "currency_code": None})
    refused(root, METRIC, "boundary")


def test_two_fixtures_may_have_different_currencies(root: Path) -> None:
    set_fixture(root, "boundary", {"amount": 0, "currency_code": "USD"})
    assert lint_findings(root) == []


def test_with_a_constant_the_rows_need_no_currency(root: Path) -> None:
    edit(root, METRIC, money(currency=VND))
    set_fixture(root, "basic", {"amount": 2}, {"amount": 3})
    set_fixture(root, "boundary", {"amount": 0})
    assert lint_findings(root) == []


# --- ratio and derived metrics take it from their parts -------------------------------------------

RATIO = {"numerator": "widget_total", "denominator": "widget_count"}
COUNT = {"measure": {"agg": "count", "expr": "amount"}}
BUILT: dict[str, dict[str, Any]] = {
    "ratio": RATIO,
    "derived": {"expression": "widget_total / widget_count"},
}


@pytest.mark.parametrize("kind", BUILT)
def test_money_built_from_a_part_with_a_currency_passes(root: Path, kind: str) -> None:
    add_metric(root, "widget_count", "simple", **COUNT)
    add_metric(root, "amount_per_widget", kind, unit="currency", **BUILT[kind])
    assert lint_findings(root) == []


@pytest.mark.parametrize("kind", BUILT)
def test_a_currency_on_a_ratio_or_derived_metric_is_refused(root: Path, kind: str) -> None:
    add_metric(root, "widget_count", "simple", **COUNT)
    fields = BUILT[kind] | {"unit": "currency", "currency": VND}
    refused(root, add_metric(root, "amount_per_widget", kind, **fields), "currency")


def test_a_nested_part_may_carry_the_currency(root: Path) -> None:
    add_metric(root, "widget_count", "simple", **COUNT)
    add_metric(root, "amount_per_widget", "ratio", unit="currency", **RATIO)
    add_metric(
        root,
        "amount_per_ten",
        "derived",
        unit="currency",
        expression="amount_per_widget * 10",
    )
    assert lint_findings(root) == []


@pytest.mark.parametrize("kind", BUILT)
def test_money_built_from_no_amount_is_refused(root: Path, kind: str) -> None:
    """Counts over counts are no money, whatever the unit says."""
    edit(root, METRIC, money(unit="count", currency=None))
    add_metric(root, "widget_count", "simple", **COUNT)
    path = add_metric(root, "amount_per_widget", kind, unit="currency", **BUILT[kind])
    refused(root, path, "currency")


def test_a_ratio_that_is_no_money_needs_no_currency(root: Path) -> None:
    edit(root, METRIC, money(unit="count", currency=None))
    add_metric(root, "widget_count", "simple", **COUNT)
    add_metric(root, "amount_per_widget", "ratio", unit="ratio", **RATIO)
    assert lint_findings(root) == []


@pytest.mark.parametrize(("other", "passes"), [(VND, True), (USD, False)], ids=["same", "other"])
def test_constant_currencies_of_the_parts_must_agree(
    root: Path, other: dict[str, str], passes: bool
) -> None:
    edit(root, METRIC, money(currency=VND))
    add_metric(root, "widget_fees", "simple", unit="currency", currency=other)
    expression = "widget_total - widget_fees"
    path = add_metric(root, "net_total", "derived", unit="currency", expression=expression)
    if passes:
        assert lint_findings(root) == []
    else:
        refused(root, path, "VND", "USD")


@pytest.mark.parametrize("unit", ["ratio", "count"])
def test_two_currencies_are_refused_whatever_the_unit_of_the_result(root: Path, unit: str) -> None:
    """A return on ad spend divides revenue in one currency by spend in another."""
    edit(root, METRIC, money(currency=VND))
    add_metric(root, "widget_fees", "simple", unit="currency", currency=USD)
    fields = {"numerator": "widget_total", "denominator": "widget_fees"}
    refused(root, add_metric(root, "return_on_fees", "ratio", unit=unit, **fields), "VND", "USD")


def test_a_currency_code_is_no_unit(root: Path) -> None:
    """`unit: VND` would be money that no currency rule sees."""
    edit(root, METRIC, money(unit="VND", currency=None))
    refused(root, METRIC, "VND", "currency code")


def test_a_nested_constant_must_agree_too(root: Path) -> None:
    edit(root, METRIC, money(currency=VND))
    add_metric(root, "widget_count", "simple", **COUNT)
    add_metric(root, "amount_per_widget", "ratio", unit="currency", **RATIO)
    add_metric(root, "widget_fees", "simple", unit="currency", currency=USD)
    expression = "amount_per_widget - widget_fees"
    path = add_metric(root, "net_per_widget", "derived", unit="currency", expression=expression)
    refused(root, path, "VND", "USD")


# --- the root packs -------------------------------------------------------------------------------

CORE_MONEY = {"gross_sales_amount", "gross_sales_amount_7d", "refund_amount"}


def test_core_declares_the_currency_column_on_every_money_metric(repo_root: Path) -> None:
    folder = repo_root / "packs/core/metrics"
    yaml = YAML(typ="safe", pure=True)
    metrics = [
        yaml.load(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.yaml"))
    ]
    adds = {m["id"]: m for m in metrics if m["type"] in ("simple", "cumulative")}
    assert {name for name, m in adds.items() if m["unit"] == "currency"} == CORE_MONEY
    declared = {name: dict(m["currency"]) for name, m in adds.items() if m.get("currency")}
    assert declared == dict.fromkeys(CORE_MONEY, COLUMN)
    assert not [m["id"] for m in metrics if m["type"] in ("ratio", "derived") and m.get("currency")]
