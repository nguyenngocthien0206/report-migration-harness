"""The root pack `marketing` (`marketing-pack`, SPEC 15.4, 15.5; D-053).

Solved when: "Every metric of `marketing` passes its fixtures through both semantic bindings". That
includes USD to VND conversion. `test_root_metrics.py` runs the command once over everything.

The list of metrics, their kind, entity, period, rounding and unit are written here by hand from
SPEC 15.4 and the interface of the problem, so a metric that goes missing or changes its meaning
fails. `marketing_oracle.py` computes every fixture a second time without SQL, and its `MISTAKES`
a third time in a plausible wrong way, which some fixture of the metric has to show.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from fractions import Fraction
from typing import Any

import pack_checks
import pytest
from estate_project import Results
from marketing_oracle import LOOKBACK, METRICS, MISTAKES, attributed, expected_rows, moment
from metric_oracle import as_series, assert_expected, exact, period
from semantic_support import ROOT, Done, read_yaml

NAME = "marketing"
PACK = f"packs/{NAME}"

# id -> (type, entity, grain, time column of the pack, decimals after the aggregation, unit)
type Shape = tuple[str, str | None, str, str | None, int | None, str]
SPEND_DAY = ("simple", "ad_spend_daily", "day", "spend_date")
ORDER_DAY = ("simple", "conversions", "day", "conversion_date")
SPEC_15_4: dict[str, Shape] = {
    "ad_spend": (*SPEND_DAY, 2, "currency"),
    "impressions": (*SPEND_DAY, None, "count"),
    "clicks": (*SPEND_DAY, None, "count"),
    "ctr": ("ratio", None, "day", None, 4, "ratio"),
    "cpc": ("ratio", None, "day", None, 2, "currency"),
    "cpm": ("derived", None, "day", None, 2, "currency"),
    "conversions": (*ORDER_DAY, None, "count"),
    "cpa": ("ratio", None, "month", "period_start", 2, "currency"),
    "roas": ("ratio", None, "month", "period_start", 4, "ratio"),
    "cac": ("ratio", None, "month", "period_start", 2, "currency"),
}
PARTS: dict[str, Shape] = {
    "conversion_revenue": (*ORDER_DAY, 2, "currency"),
    "attributed_revenue": (*ORDER_DAY, 2, "currency"),
    "attributed_conversions": (*ORDER_DAY, None, "count"),
    "new_customers": (*ORDER_DAY, None, "count"),
}
SHAPES = SPEC_15_4 | PARTS
RATIOS = {
    "ctr": ("clicks", "impressions"),
    "cpc": ("ad_spend", "clicks"),
    "cpa": ("ad_spend", "attributed_conversions"),
    "roas": ("attributed_revenue", "ad_spend"),
    "cac": ("ad_spend", "new_customers"),
}
CONVERTED = {"ad_spend", "conversion_revenue", "attributed_revenue"}
ON_CONVERTED = CONVERTED | {"cpc", "cpm", "cpa", "roas", "cac"}
LAST_TOUCH = "last_campaign_touch_at >= timestamp_add('day', -:lookback_days, converted_at)"
FILTERS = {
    "attributed_revenue": [LAST_TOUCH],
    "attributed_conversions": [LAST_TOUCH],
    "new_customers": ["is_new_customer"],
}

# The reference entities and the columns that the metrics and the demo migrations need.
ENTITIES: dict[str, dict[str, str]] = {
    "campaigns": {
        "campaign_code": "string",
        "campaign_name": "string",
        "channel": "string",
        "status": "string",
    },
    "ad_spend_daily": {
        "spend_date": "date",
        "campaign_code": "string",
        "spend_amount": "number",
        "currency_code": "string",
        "impressions": "integer",
        "clicks": "integer",
    },
    "touchpoints": {
        "touchpoint_id": "integer",
        "visitor_id": "integer",
        "campaign_code": "string",
        "channel": "string",
        "touched_at": "timestamp",
    },
    "conversions": {
        "order_id": "string",
        "converted_at": "timestamp",
        "conversion_date": "date",
        "revenue": "number",
        "currency_code": "string",
        "is_new_customer": "boolean",
        "last_campaign_code": "string",
        "last_campaign_touch_at": "timestamp",
        "visitor_id": "integer",
    },
    "fx_rates": {
        "rate_date": "date",
        "from_currency": "string",
        "to_currency": "string",
        "rate_type": "string",
        "rate": "number",
    },
}
KEYS = {
    "campaigns": ["campaign_code"],
    "ad_spend_daily": ["spend_date", "campaign_code"],
    "touchpoints": ["touchpoint_id"],
    "conversions": ["order_id"],
    "fx_rates": ["rate_date", "from_currency", "to_currency", "rate_type"],
}
# What may be unknown, and only that: a null anywhere else would be a silent gap.
OPTIONAL = {
    "touchpoints": {"campaign_code"},
    "conversions": {
        "is_new_customer",
        "last_campaign_code",
        "last_campaign_touch_at",
        "visitor_id",
    },
}


def pack() -> Any:
    return read_yaml(ROOT / PACK / "pack.yaml")


def definition(name: str) -> Any:
    return pack_checks.definition(NAME, name)


def fixtures(name: str) -> dict[str, Any]:
    return pack_checks.fixtures(NAME, name)


def columns(entity: str) -> dict[str, Any]:
    path = ROOT / PACK / "reference-contracts" / f"{entity}.odcs.yaml"
    assert path.is_file(), f"the entity {entity} is missing"
    contract = read_yaml(path)
    assert (contract["id"], contract["version"]) == (f"ref.{NAME}.{entity}", "1.0.0")
    (table,) = contract["schema"]
    assert table["name"] == entity
    return {item["name"]: item for item in table["properties"]}


def time_column(name: str) -> str:
    """The period column of the fixtures: a ratio by day has the one that its parts share."""
    return SHAPES[name][3] or "spend_date"


def spend_and_orders(data: Any) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every row with an amount of a fixture, with its date."""
    for row in data["inputs"].get("ad_spend_daily", []):
        yield str(row["spend_date"]), dict(row)
    for row in data["inputs"].get("conversions", []):
        yield str(row["conversion_date"]), dict(row)


# --- the pack -------------------------------------------------------------------------------------


def test_the_pack_is_stable_1_0_0_and_names_its_migrations() -> None:
    data = pack()
    assert (data["version"], data["status"], data["id_prefix"]) == ("1.0.0", "stable", "MKT")
    assert [dict(item) for item in data["depends_on"]] == [{"name": "core", "version": "^1.0"}]
    assert list(data["provides"]["evals"]) == ["MKT-001", "MKT-002"]


def test_the_project_pins_the_pack() -> None:
    pins = {item["name"]: item["version"] for item in read_yaml(ROOT / "harness.yaml")["packs"]}
    assert pins[NAME] == "^1.0"


def test_the_pack_has_exactly_the_metrics_of_spec_15_4_and_their_parts() -> None:
    assert set(pack()["provides"]["metrics"]) == set(SHAPES)
    present = {path.stem for path in (ROOT / PACK / "metrics").glob("*.yaml")}
    assert present == set(SHAPES)
    assert set(METRICS) == set(SHAPES), "the second computation covers every metric"


def test_the_pack_has_the_reference_entities_and_the_parity_profile() -> None:
    provides = pack()["provides"]
    assert set(provides["reference_contracts"]) == set(ENTITIES)
    assert list(provides["parity_profiles"]) == ["campaign_performance"]


@pytest.mark.parametrize("name", ENTITIES)
def test_an_entity_has_the_columns_that_metrics_and_migrations_need(name: str) -> None:
    found = columns(name)
    assert {column: str(item["logicalType"]) for column, item in found.items()} == ENTITIES[name]
    assert not [column for column, item in found.items() if not item.get("description")]
    keyed = [item for item in found.values() if item.get("primaryKey")]
    keyed.sort(key=lambda item: item.get("primaryKeyPosition", 1))
    assert [item["name"] for item in keyed] == KEYS[name]
    optional = {column for column, item in found.items() if not item.get("required")}
    assert optional == OPTIONAL.get(name, set())


@pytest.mark.parametrize("name", ENTITIES)
def test_an_entity_holds_no_personal_data(name: str) -> None:
    """A visitor is a number of the web analytics, never an address, a cookie or a device."""
    personal = (
        r"phone|e?mail|(^|_)ip(_|$)|address|birth|cookie|device|user_agent|customer_(id|name)"
    )
    for column, item in columns(name).items():
        assert not re.search(personal, column), column
        tags = {tag["property"] for tag in item.get("customProperties") or []}
        assert "harness.personalData" not in tags, column


def test_the_glossary_has_thirty_terms_or_more_in_both_languages() -> None:
    pack_checks.assert_glossary(NAME)


def test_the_pack_ships_checks_profiles_notes_and_a_readme_in_both_languages() -> None:
    pack_checks.assert_has_the_other_parts(NAME)


def test_the_pack_rules_find_nothing() -> None:
    assert (ROOT / PACK / "metrics" / "roas.yaml").is_file(), "there is nothing to check"
    assert pack_checks.lint_findings(NAME) == []


def test_the_parity_profile_allows_no_wrong_amount() -> None:
    """One unit in the fourth decimal of ROAS at most: below a cent and below one order."""
    profile = read_yaml(ROOT / PACK / "parity-profiles" / "campaign_performance.yaml")
    assert exact(profile["measures"].get("abs_tolerance", 0)) <= Fraction(1, 10000)
    assert exact(profile["measures"].get("rel_tolerance", 0)) == 0
    assert exact(profile.get("max_key_mismatch", 0)) == 0
    assert str(profile["measures"].get("reason") or "").strip()


# --- what the metrics mean ------------------------------------------------------------------------


@pytest.mark.parametrize("name", SHAPES)
def test_a_metric_has_the_kind_entity_period_and_rounding_of_its_definition(name: str) -> None:
    data = definition(name)
    kind, entity, grain, time, decimals, unit = SHAPES[name]
    assert (data["type"], data.get("entity"), data["grain"]) == (kind, entity, grain)
    assert data.get("time_dimension") == time
    assert (data.get("rounding") or {}).get("decimals") == decimals
    assert data["unit"] == unit
    if name in RATIOS:
        assert (data["numerator"], data["denominator"]) == RATIOS[name]
    if name in CONVERTED:
        assert data["currency"]["column"] == "currency_code"
        assert dict(data["currency"]["convert"]) == {
            "to": "VND",
            "entity": "fx_rates",
            "rate_type": "FIRST_DAY",
            "rate_date": "month_start",
        }
    else:
        assert "convert" not in (data.get("currency") or {}), "it would convert twice"


@pytest.mark.parametrize("name", SHAPES)
def test_the_filters_are_those_of_the_definition(name: str) -> None:
    """A filter that nobody asked for drops orders or spend without a trace."""
    data = definition(name)
    assert [str(item) for item in data.get("filters") or []] == FILTERS.get(name, [])
    parameters = data.get("parameters") or {}
    if LAST_TOUCH in FILTERS.get(name, []):
        assert set(parameters) == {"lookback_days"}
        found = parameters["lookback_days"]
        assert (found["type"], found["default"]) == ("integer", 7)
    else:
        assert not parameters, "the definition has no switch"


def test_cpm_is_the_spend_of_a_thousand_impressions() -> None:
    expression = str(definition("cpm")["expression"])
    assert set(re.findall(r"[a-z_]+", expression)) & set(SHAPES) == {"ad_spend", "impressions"}
    assert "1000" in expression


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
        assert not data.get("parameters"), f"{case}: the second computation uses the defaults"
        wanted = expected_rows(name, data["inputs"])
        assert_expected(name, time_column(name), wanted, data, case)


@pytest.mark.parametrize("name", SHAPES)
def test_fixture_tolerances_hide_no_error(name: str) -> None:
    """A tolerance may cover the last digit of the metric, never more. A count has none."""
    decimals = SHAPES[name][4]
    allowed = Fraction(0) if decimals is None else Fraction(1, 10**decimals)
    for case, data in fixtures(name).items():
        assert exact(data["tolerance"].get("abs", 0)) <= allowed, case
        assert exact(data["tolerance"].get("rel", 0)) == 0, case


@pytest.mark.parametrize(
    ("name", "mistake"), MISTAKES, ids=[f"{name}-{mistake}" for name, mistake in MISTAKES]
)
def test_a_fixture_shows_the_mistake(name: str, mistake: str) -> None:
    """Fixtures that a wrong formula passes prove nothing."""
    wrong = MISTAKES[name, mistake]
    shown = False
    for case, data in fixtures(name).items():
        try:
            assert_expected(name, time_column(name), wrong(data["inputs"]), data, case)
        except AssertionError:
            shown = True
    assert shown, f"every fixture of {name} passes with: {mistake}"


@pytest.mark.parametrize("name", sorted(ON_CONVERTED))
def test_usd_to_vnd_has_a_value_and_a_period_without_a_rate_is_null(name: str) -> None:
    """The owner's decision: no partial sum. Both sides have to be in the fixtures."""
    values, nulls = 0, 0
    grain = SHAPES[name][2]
    for data in fixtures(name).values():
        rated = {period(row["rate_date"], "month") for row in data["inputs"].get("fx_rates", [])}
        foreign = {
            period(day, grain)
            for day, row in spend_and_orders(data)
            if row["currency_code"] != "VND"
        }
        for start, shown in as_series(data["expected"], time_column(name), name).items():
            if start in foreign:
                values += shown is not None and period(start, "month") in rated
                nulls += shown is None
    assert min(values, nulls) > 0, (values, nulls)


def test_the_first_day_of_the_month_gives_the_rate_and_no_other_day() -> None:
    """A second rate inside the month, or another type of rate, must not matter."""
    others = [
        row
        for name in CONVERTED
        for data in fixtures(name).values()
        for row in data["inputs"].get("fx_rates", [])
        if str(row["rate_date"]) != period(row["rate_date"], "month")
        or row["rate_type"] != "FIRST_DAY"
    ]
    assert others, "no fixture has a rate that must be ignored"


def test_the_lookback_is_shown_at_both_ends() -> None:
    """Exactly seven days, up to an hour more, and a touch at the moment of the order."""
    for name in ("attributed_revenue", "attributed_conversions"):
        gaps = {
            moment(row["converted_at"]) - moment(row["last_campaign_touch_at"]): attributed(row)
            for data in fixtures(name).values()
            for row in data["inputs"]["conversions"]
            if row.get("last_campaign_touch_at") is not None
        }
        assert gaps.get(LOOKBACK) is True, name
        assert gaps.get(dt.timedelta(0)) is True, name
        late = [gap for gap in gaps if LOOKBACK < gap <= LOOKBACK + dt.timedelta(hours=1)]
        assert late, f"{name}: no order that is just too late"


@pytest.mark.parametrize("name", RATIOS)
def test_a_ratio_without_a_denominator_is_null_and_never_zero(name: str) -> None:
    nulls, values = 0, 0
    below = METRICS[RATIOS[name][1]]
    for case, data in fixtures(name).items():
        known: set[str] = set()
        for start, value in below(data["inputs"]).items():
            if value:
                known.add(period(start, SHAPES[name][2]))
        for start, shown in as_series(data["expected"], time_column(name), name).items():
            if start not in known:
                assert shown is None, f"{case} {start}: nothing to divide by"
                nulls += 1
            elif shown is not None:
                values += 1
    assert min(nulls, values) > 0, (nulls, values)


# --- through both bindings ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[int, Done]]:
    yield pack_checks.run_groups(tmp_path_factory.mktemp("marketing-pack"), NAME, sorted(SHAPES))


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_metric_passes_its_fixtures_through_both_bindings(
    runs: Results[int, Done], name: str
) -> None:
    pack_checks.assert_passed(runs, NAME, sorted(SHAPES), name)
