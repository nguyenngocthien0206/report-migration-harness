"""The root pack `retail-ecommerce` (SPEC 15.4, 15.5; D-053, Q-051).

Solved when: "Every metric of `retail-ecommerce` and `core` passes its fixtures through both
semantic bindings (`uv run harness metrics test`)". This module has the retail metrics in groups
that run side by side; `test_root_metrics.py` runs the command once over everything.

The list of metrics, their kind, entity, period and rounding are written here by hand from SPEC
15.4 and the interface of the problem, so a metric that goes missing or changes its meaning fails.
`retail_oracle.py` computes every fixture a second time without SQL.
"""

from __future__ import annotations

from collections.abc import Iterator
from fractions import Fraction
from typing import Any

import pack_checks
import pytest
from estate_project import Results
from metric_oracle import as_series, assert_expected, exact, rounded
from retail_oracle import METRICS, expected_rows
from semantic_support import ROOT, Done, read_yaml

NAME = "retail-ecommerce"
PACK = f"packs/{NAME}"

# id -> (type, entity, grain, time column, decimals after the aggregation, unit is money)
type Shape = tuple[str, str | None, str, str, int | None, bool]
SPEC_15_4: dict[str, Shape] = {
    "gross_merchandise_value": ("simple", "order_lines", "day", "order_date", 2, True),
    "net_revenue": ("simple", "orders", "day", "order_date", 0, True),
    "orders_count": ("simple", "orders", "day", "order_date", None, False),
    "average_order_value": ("ratio", None, "day", "order_date", 0, True),
    "units_sold": ("simple", "order_lines", "day", "order_date", None, False),
    "return_rate": ("derived", None, "month", "period_start", 4, False),
    "refund_amount": ("simple", "returns", "day", "return_date", 2, True),
    "sell_through_rate": ("derived", None, "quarter", "period_start", 4, False),
    "inventory_turnover": ("derived", None, "quarter", "period_start", 4, False),
    "stock_cover_days": ("derived", None, "quarter", "period_start", 1, False),
    "conversion_rate": ("ratio", None, "day", "session_date", 4, False),
    "basket_size": ("ratio", None, "day", "order_date", 4, False),
}
QUARTERLY = ("quarter", "quarter_start")
PARTS: dict[str, Shape] = {
    "units_returned": ("simple", "returns", "day", "return_date", None, False),
    "cost_of_goods_sold": ("simple", "order_lines", "day", "order_date", 2, True),
    "average_inventory_value": ("simple", "inventory_snapshots", *QUARTERLY, 2, True),
    "closing_inventory_units": ("simple", "inventory_snapshots", *QUARTERLY, None, False),
    "web_sessions_count": ("simple", "web_sessions", "day", "session_date", None, False),
    "converted_sessions_count": ("simple", "web_sessions", "day", "session_date", None, False),
}
SHAPES = SPEC_15_4 | PARTS
RATIOS = {
    "average_order_value": ("net_revenue", "orders_count"),
    "conversion_rate": ("converted_sessions_count", "web_sessions_count"),
    "basket_size": ("units_sold", "orders_count"),
}
PARAMETERS: dict[str, dict[str, Any]] = {
    "net_revenue": {"include_pending": True},
    "gross_merchandise_value": {"include_cancelled": False},
    "stock_cover_days": {"days_in_period": 90},
}
# A metric that reads the status of an order may let a project leave pending orders out, so that
# both parts of a ratio can be switched together. They count unless a project says otherwise.
PENDING = {"include_pending": True}

# The reference entities and the columns that the metrics and the demo migrations need.
ENTITIES: dict[str, dict[str, str]] = {
    "orders": {
        "order_id": "integer",
        "order_date": "date",
        "region": "string",
        "customer_id": "integer",
        "gross_amount_incl_tax": "number",
        "tax_rate": "number",
        "currency_code": "string",
        "status": "string",
        "is_deleted": "boolean",
    },
    "order_lines": {
        "order_id": "integer",
        "line_number": "integer",
        "order_date": "date",
        "product_code": "string",
        "category_code": "string",
        "store_code": "string",
        "quantity": "integer",
        "line_amount_incl_tax": "number",
        "unit_cost": "number",
        "tax_rate": "number",
        "currency_code": "string",
        "status": "string",
        "is_deleted": "boolean",
    },
    "returns": {
        "return_id": "integer",
        "order_id": "integer",
        "line_number": "integer",
        "return_date": "date",
        "product_code": "string",
        "store_code": "string",
        "quantity": "integer",
        "refund_amount_incl_tax": "number",
        "currency_code": "string",
        "status": "string",
        "is_deleted": "boolean",
    },
    "inventory_snapshots": {
        "quarter_start": "date",
        "store_code": "string",
        "product_code": "string",
        "opening_quantity": "integer",
        "opening_unit_cost": "number",
        "closing_quantity": "integer",
        "closing_unit_cost": "number",
        "currency_code": "string",
    },
    "products": {
        "product_code": "string",
        "product_name": "string",
        "category_code": "string",
        "unit_cost": "number",
        "currency_code": "string",
    },
    "stores": {
        "store_code": "string",
        "store_name": "string",
        "region": "string",
        "closed_date": "date",
    },
    "customers": {"customer_id": "integer", "first_order_date": "date"},
    "web_sessions": {
        "session_id": "string",
        "session_date": "date",
        "customer_id": "integer",
        "has_order": "boolean",
        "is_bot": "boolean",
    },
}


def pack() -> Any:
    return read_yaml(ROOT / PACK / "pack.yaml")


def definition(name: str) -> Any:
    return pack_checks.definition(NAME, name)


def fixtures(name: str) -> dict[str, Any]:
    return pack_checks.fixtures(NAME, name)


# --- the pack -------------------------------------------------------------------------------------


def test_the_pack_is_stable_1_0_0_and_names_its_migrations() -> None:
    data = pack()
    assert (data["version"], data["status"], data["id_prefix"]) == ("1.0.0", "stable", "RET")
    assert [dict(item) for item in data["depends_on"]] == [{"name": "core", "version": "^1.0"}]
    assert list(data["provides"]["evals"]) == ["RET-001", "RET-002", "RET-003"]


def test_the_project_pins_the_pack() -> None:
    pins = {item["name"]: item["version"] for item in read_yaml(ROOT / "harness.yaml")["packs"]}
    assert pins["retail-ecommerce"] == "^1.0"


def test_the_pack_has_exactly_the_metrics_of_spec_15_4_and_their_parts() -> None:
    assert set(pack()["provides"]["metrics"]) == set(SHAPES)
    present = {path.stem for path in (ROOT / PACK / "metrics").glob("*.yaml")}
    assert present == set(SHAPES)
    assert set(METRICS) == set(SHAPES), "the second computation covers every metric"


def test_the_pack_has_the_eight_reference_entities_of_spec_15_4() -> None:
    assert set(pack()["provides"]["reference_contracts"]) == set(ENTITIES)


@pytest.mark.parametrize("name", ENTITIES)
def test_an_entity_has_the_columns_that_metrics_and_migrations_need(name: str) -> None:
    contract = read_yaml(ROOT / PACK / "reference-contracts" / f"{name}.odcs.yaml")
    assert (contract["id"], contract["version"]) == (f"ref.retail-ecommerce.{name}", "1.0.0")
    (table,) = contract["schema"]
    assert table["name"] == name
    columns = {item["name"]: item for item in table["properties"]}
    assert {column: str(item["logicalType"]) for column, item in columns.items()} == ENTITIES[name]
    assert not [column for column, item in columns.items() if not item.get("description")]


def test_customers_hold_no_personal_data() -> None:
    """D-053 and SPEC 15.6: a customer is a number, never a name, an address or a phone."""
    assert set(ENTITIES["customers"]) == {"customer_id", "first_order_date"}


def test_the_glossary_has_thirty_terms_or_more_in_both_languages() -> None:
    pack_checks.assert_glossary(NAME)


def test_the_pack_ships_checks_profiles_notes_and_a_readme_in_both_languages() -> None:
    """SPEC 15.4: every industry pack has them. `tests/unit/test_pack_core_content.py` runs the
    examples of every check of every pack on the reference engine."""
    pack_checks.assert_has_the_other_parts(NAME)


def test_the_pack_rules_find_nothing() -> None:
    assert (ROOT / PACK / "metrics" / "net_revenue.yaml").is_file(), "there is nothing to check"
    assert pack_checks.lint_findings(NAME) == []


# --- what the metrics mean ------------------------------------------------------------------------


@pytest.mark.parametrize("name", SHAPES)
def test_a_metric_has_the_kind_entity_period_and_rounding_of_its_definition(name: str) -> None:
    data = definition(name)
    kind, entity, grain, time, decimals, money = SHAPES[name]
    assert (data["type"], data.get("entity"), data["grain"]) == (kind, entity, grain)
    assert data["time_dimension"] == time
    assert (data.get("rounding") or {}).get("decimals") == decimals
    assert (data["unit"] == "currency") == money
    if money and kind == "simple":
        assert dict(data["currency"]) == {"column": "currency_code"}
    else:
        assert "currency" not in data
    if name in RATIOS:
        assert (data["numerator"], data["denominator"]) == RATIOS[name]
    defaults = {key: item["default"] for key, item in (data.get("parameters") or {}).items()}
    wanted = PARAMETERS.get(name, {})
    assert defaults in (wanted, wanted | PENDING)


@pytest.mark.parametrize("name", SHAPES)
def test_a_metric_has_three_fixtures_or_more_that_differ(name: str) -> None:
    """SPEC 15.3: a normal case, a boundary and an edge case, not one case three times."""
    found = fixtures(name)
    assert len(found) >= 3
    inputs = [str(item["inputs"]) for item in found.values()]
    assert len(set(inputs)) == len(inputs)
    assert any(len(item["expected"]) > 1 for item in found.values()), "no case has two periods"
    assert [case for case, item in found.items() if not str(item["description"]).strip()] == []


# --- the expected rows, computed a second time ----------------------------------------------------


@pytest.mark.parametrize("name", SHAPES)
def test_the_expected_rows_equal_a_computation_without_sql(name: str) -> None:
    for case, data in fixtures(name).items():
        wanted = expected_rows(name, data["inputs"])
        assert_expected(name, SHAPES[name][3], wanted, data, case)


@pytest.mark.parametrize("name", SHAPES)
def test_fixture_tolerances_hide_no_error(name: str) -> None:
    """A tolerance may cover the last digit of the metric, never more."""
    decimals = SHAPES[name][4] or 0
    for case, data in fixtures(name).items():
        assert exact(data["tolerance"].get("abs", 0)) <= Fraction(1, 10**decimals), case
        assert exact(data["tolerance"].get("rel", 0)) == 0, case


@pytest.mark.parametrize(
    ("name", "numerator", "denominator"),
    [
        ("return_rate", "units_returned", "units_sold"),
        ("inventory_turnover", "cost_of_goods_sold", "average_inventory_value"),
    ],
)
def test_nothing_happened_is_zero_and_no_denominator_is_null(
    name: str, numerator: str, denominator: str
) -> None:
    """Owner, 2026-12-24. The fixtures must have both cases, and a period with a real value."""
    grain, time = SHAPES[name][2:4]
    zero, null, value = 0, 0, 0
    for case, data in fixtures(name).items():
        above = METRICS[numerator](data["inputs"], grain)  # type: ignore[call-arg]
        below = METRICS[denominator](data["inputs"], grain)  # type: ignore[call-arg]
        for start, shown in as_series(data["expected"], time, name).items():
            if not below.get(start):
                assert shown is None, f"{case} {start}: nothing to divide by"
                null += 1
            elif start not in above:
                assert shown == 0, f"{case} {start}: {shown}, but nothing happened"
                zero += 1
            else:
                value += 1
    assert min(zero, null, value) > 0, (zero, null, value)


def test_the_second_computation_rounds_half_away_from_zero() -> None:
    """The helper itself, against numbers worked out by hand."""
    given = {"2.5": 3, "-2.5": -3, "2.4999": 2, "0": 0}
    assert {text: rounded(exact(text), 0) for text in given} == given
    assert rounded(Fraction(2, 3), 4) == Fraction(6667, 10000)


# --- through both bindings ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[int, Done]]:
    yield pack_checks.run_groups(tmp_path_factory.mktemp("retail-pack"), NAME, sorted(SHAPES))


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_metric_passes_its_fixtures_through_both_bindings(
    runs: Results[int, Done], name: str
) -> None:
    pack_checks.assert_passed(runs, NAME, sorted(SHAPES), name)
