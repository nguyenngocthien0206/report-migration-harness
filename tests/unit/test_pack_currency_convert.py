"""PCK-001 for `currency.convert` (D-038): amounts of several currencies, converted by a rate table.

Solved when (`marketing-pack`): "A metric that adds money in different currencies without a
conversion fails lint". `test_pack_currency.py` holds the metrics without a conversion. Here a
metric names the currency of its result, the reference entity with the rates and the date of the
rate. What nobody can convert is still refused: a row without a currency, a rate table of another
shape, and a ratio over parts that end up in two currencies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from currency_support import (
    BUILT,
    COLUMN,
    COUNT,
    DAY,
    USD,
    VND,
    add_metric,
    dump,
    edit,
    fixture,
    money,
    money_pack,
    refused,
    set_fixture,
)
from pydantic import ValidationError

from harness.core.artifacts.knowledge import MetricCurrency
from packs_support import FIXTURES, METRIC, PACK, SAMPLE, lint_findings

RATES = f"{SAMPLE}/reference-contracts/fx_rates.odcs.yaml"
CONVERT = {
    "to": "VND",
    "entity": "fx_rates",
    "rate_type": "FIRST_DAY",
    "rate_date": "month_start",
}
RATE_COLUMNS = {
    "rate_date": "date",
    "from_currency": "string",
    "to_currency": "string",
    "rate_type": "string",
    "rate": "number",
}
FROM_COLUMN = {**COLUMN, "convert": CONVERT}
FROM_USD = {**USD, "convert": CONVERT}


def converting(currency: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """The same currency with another conversion; a None field is removed."""
    convert = {k: v for k, v in (currency["convert"] | changes).items() if v is not None}
    return currency | {"convert": convert}


def rates(columns: dict[str, str]) -> dict[str, Any]:
    """The reference contract of the rates with these columns."""
    return {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": "ref.sample.fx_rates",
        "name": "fx_rates",
        "version": "1.0.0",
        "status": "active",
        "schema": [
            {
                "name": "fx_rates",
                "physicalType": "table",
                "properties": [
                    {"name": name, "logicalType": kind, "required": True}
                    for name, kind in columns.items()
                ],
            }
        ],
    }


@pytest.fixture
def root(project: Path) -> Path:
    """The pack of `test_pack_currency.py` with a rate table. The metric still converts nothing."""
    money_pack(project)
    dump(project, RATES, rates(RATE_COLUMNS))
    edit(project, PACK, lambda data: data["provides"]["reference_contracts"].append("fx_rates"))
    return project


def two_currencies(root: Path) -> None:
    """The case `basic` adds dong and dollars, and lists the rate."""
    data = fixture(
        {"amount": 2, "currency_code": "VND"},
        {"amount": 3, "currency_code": "USD"},
    )
    data["inputs"]["fx_rates"] = [
        {
            "rate_date": "2026-01-01",
            "from_currency": "USD",
            "to_currency": "VND",
            "rate_type": "FIRST_DAY",
            "rate": 25000,
        }
    ]
    dump(root, f"{FIXTURES}/basic.yaml", data)


# --- two currencies in one fixture ----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["simple", "cumulative"])
def test_money_in_two_currencies_without_a_conversion_is_refused(root: Path, kind: str) -> None:
    """A rate table in the pack, and even in the fixture, converts nothing by itself."""
    edit(root, METRIC, money(type=kind, currency=COLUMN))
    two_currencies(root)
    refused(root, METRIC, "basic", "USD", "VND")


@pytest.mark.parametrize("kind", ["simple", "cumulative"])
@pytest.mark.parametrize("rate_date", ["month_start", "day"])
def test_money_in_two_currencies_with_a_conversion_passes(
    root: Path, kind: str, rate_date: str
) -> None:
    edit(root, METRIC, money(type=kind, currency=converting(FROM_COLUMN, rate_date=rate_date)))
    two_currencies(root)
    assert lint_findings(root) == []


@pytest.mark.parametrize("row", [{"amount": 3, "currency_code": None}, {"amount": 3}], ids=str)
def test_a_row_without_a_currency_is_refused_with_a_conversion_too(
    root: Path, row: dict[str, Any]
) -> None:
    """Nobody knows which rate it needs."""
    edit(root, METRIC, money(currency=FROM_COLUMN))
    set_fixture(root, "basic", {"amount": 2, "currency_code": "VND"}, row)
    refused(root, METRIC, "basic")


def test_a_constant_currency_is_converted_and_its_rows_need_no_code(root: Path) -> None:
    edit(root, METRIC, money(currency=FROM_USD))
    set_fixture(root, "basic", {"amount": 2}, {"amount": 3})
    set_fixture(root, "boundary", {"amount": 0})
    assert lint_findings(root) == []


def test_the_currency_column_must_exist_with_a_conversion_too(root: Path) -> None:
    edit(root, METRIC, money(currency=FROM_COLUMN | {"column": "currency_of_sale"}))
    refused(root, METRIC, "currency_of_sale", "widgets")


# --- the conversion itself ------------------------------------------------------------------------


def test_a_constant_that_is_the_target_already_has_nothing_to_convert(root: Path) -> None:
    edit(root, METRIC, money(currency=converting(FROM_USD, to="USD")))
    refused(root, METRIC, "USD")


def test_the_rate_entity_must_be_one_of_the_pack(root: Path) -> None:
    edit(root, METRIC, money(currency=converting(FROM_COLUMN, entity="bank_rates")))
    refused(root, METRIC, "bank_rates")


@pytest.mark.parametrize("column", RATE_COLUMNS)
def test_a_rate_entity_without_one_of_its_columns_is_refused(root: Path, column: str) -> None:
    edit(root, METRIC, money(currency=FROM_COLUMN))
    dump(root, RATES, rates({k: v for k, v in RATE_COLUMNS.items() if k != column}))
    refused(root, METRIC, "fx_rates", f"`{column}`")


@pytest.mark.parametrize(
    ("column", "kind"),
    [
        ("rate_date", "string"),
        ("rate_date", "timestamp"),
        ("from_currency", "integer"),
        ("to_currency", "integer"),
        ("rate_type", "integer"),
        ("rate", "string"),
    ],
)
def test_a_rate_column_of_another_type_is_refused(root: Path, column: str, kind: str) -> None:
    edit(root, METRIC, money(currency=FROM_COLUMN))
    dump(root, RATES, rates(RATE_COLUMNS | {column: kind}))
    refused(root, METRIC, "fx_rates", f"`{column}`", kind)


def test_a_rate_entity_may_have_more_columns(root: Path) -> None:
    edit(root, METRIC, money(currency=FROM_COLUMN))
    dump(root, RATES, rates(RATE_COLUMNS | {"source_name": "string"}))
    two_currencies(root)
    assert lint_findings(root) == []


def test_a_metric_that_is_no_money_converts_nothing(root: Path) -> None:
    edit(root, METRIC, money(unit="count", currency=FROM_COLUMN))
    refused(root, METRIC, "currency", "count")


# --- ratio and derived metrics see the target currency --------------------------------------------


@pytest.mark.parametrize("kind", BUILT)
def test_a_conversion_on_a_ratio_or_derived_metric_is_refused(root: Path, kind: str) -> None:
    """Its parts convert; a ratio has no amounts of its own."""
    add_metric(root, "widget_count", "simple", **COUNT)
    fields = BUILT[kind] | {"unit": "currency", "currency": FROM_USD}
    refused(root, add_metric(root, "amount_per_widget", kind, **fields), "currency")


PARTS: list[tuple[str, dict[str, Any], dict[str, Any], tuple[str, ...]]] = [
    ("both converted to dong", FROM_COLUMN, FROM_USD, ()),
    ("dollars converted, the other in dong", FROM_USD, VND, ()),
    ("a column converted, the other in dong", FROM_COLUMN, VND, ()),
    ("a column converted, the other in dollars", FROM_COLUMN, USD, ("VND", "USD")),
    ("dollars converted, the other in dollars", FROM_USD, USD, ("VND", "USD")),
    ("converted, the other in any currency", FROM_USD, COLUMN, ("VND", "currency_code")),
    ("in dong, the other in any currency", VND, COLUMN, ("VND", "currency_code")),
    ("both in any currency", COLUMN, COLUMN, ()),
    (
        "converted to two currencies",
        FROM_COLUMN,
        converting(VND | {"convert": CONVERT}, to="EUR"),
        ("VND", "EUR"),
    ),
]


@pytest.mark.parametrize("unit", ["ratio", "currency"])
@pytest.mark.parametrize(
    ("first", "second", "texts"), [p[1:] for p in PARTS], ids=[p[0] for p in PARTS]
)
def test_the_parts_of_a_ratio_agree_after_their_conversion(
    root: Path,
    first: dict[str, Any],
    second: dict[str, Any],
    texts: tuple[str, ...],
    unit: str,
) -> None:
    edit(root, METRIC, money(currency=first))
    add_metric(root, "widget_fees", "simple", unit="currency", currency=second)
    fields = {"numerator": "widget_total", "denominator": "widget_fees"}
    path = add_metric(root, "return_on_fees", "ratio", unit=unit, **fields)
    if texts:
        refused(root, path, *texts)
    else:
        assert lint_findings(root) == []


def test_a_derived_metric_adds_no_unconverted_part(root: Path) -> None:
    """The case of the problem: dong and an amount in whatever currency the source has."""
    edit(root, METRIC, money(currency=FROM_USD))
    add_metric(root, "widget_fees", "simple", unit="currency", currency=COLUMN)
    expression = "widget_total - widget_fees"
    path = add_metric(root, "widget_margin", "derived", unit="currency", expression=expression)
    refused(root, path, "VND", "currency_code")


def test_a_nested_converted_part_must_agree_too(root: Path) -> None:
    edit(root, METRIC, money(currency=FROM_COLUMN))
    add_metric(root, "widget_count", "simple", **COUNT)
    add_metric(root, "amount_per_widget", "ratio", unit="currency", **BUILT["ratio"])
    add_metric(root, "widget_fees", "simple", unit="currency", currency=USD)
    expression = "amount_per_widget - widget_fees"
    path = add_metric(root, "net_per_widget", "derived", unit="currency", expression=expression)
    refused(root, path, "VND", "USD")


# --- the model ------------------------------------------------------------------------------------


@pytest.mark.parametrize("source", [COLUMN, USD], ids=["column", "const"])
@pytest.mark.parametrize("rate_date", ["month_start", "day"])
def test_the_model_reads_a_conversion(source: dict[str, str], rate_date: str) -> None:
    given = {**source, "convert": CONVERT | {"rate_date": rate_date}}
    found = MetricCurrency.model_validate(given)
    assert found.model_dump(exclude_none=True) == given


WRONG_CONVERSIONS: dict[str, Any] = {
    **{f"no {name}": {k: v for k, v in CONVERT.items() if k != name} for name in CONVERT},
    "a code in small letters": CONVERT | {"to": "vnd"},
    "a code of four letters": CONVERT | {"to": "VNDX"},
    "an empty rate type": CONVERT | {"rate_type": ""},
    "a rate date that no rule knows": CONVERT | {"rate_date": "month_end"},
    "a field that nothing reads": CONVERT | {"rate": 25000},
    "a code instead of a rule": "VND",
}


@pytest.mark.parametrize("convert", WRONG_CONVERSIONS.values(), ids=WRONG_CONVERSIONS.keys())
def test_an_incomplete_conversion_is_no_metric(root: Path, convert: Any) -> None:
    with pytest.raises(ValidationError):
        MetricCurrency.model_validate({**COLUMN, "convert": convert})
    edit(root, METRIC, money(currency={**COLUMN, "convert": convert}))
    errors = [f for f in lint_findings(root) if f.severity == "error"]
    assert errors, "lint accepts it"
    assert {f.location.partition(":")[0] for f in errors} == {METRIC}, errors


def test_a_conversion_does_not_say_what_currency_the_amounts_have() -> None:
    with pytest.raises(ValidationError):
        MetricCurrency.model_validate({"convert": CONVERT})


def test_the_rows_of_this_module_are_dated_in_the_month_of_the_rate() -> None:
    """Otherwise `two_currencies` would be a case that nobody can convert."""
    assert DAY.startswith("2026-01-")
