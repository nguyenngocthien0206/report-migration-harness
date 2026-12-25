"""The root pack `telco` (`telco-pack`, SPEC 15.4, 15.5; D-053, Q-051).

Solved when: "Every metric of `telco` passes its fixtures through both semantic bindings". This
module has the telco metrics in groups that run side by side; `test_root_metrics.py` runs the
command once over everything.

The list of metrics, their kind, entity, period, rounding and unit are written here by hand from
SPEC 15.4 and the interface of the problem, so a metric that goes missing or changes its meaning
fails. `telco_oracle.py` computes every fixture a second time without SQL, and its `MISTAKES` a
third time in a plausible wrong way, which some fixture of the metric has to show.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from fractions import Fraction
from typing import Any

import pack_checks
import pytest
from estate_project import Results
from metric_oracle import as_series, assert_expected, exact
from semantic_support import ROOT, Done, read_yaml
from telco_oracle import METRICS, MISTAKES, expected_rows

NAME = "telco"
PACK = f"packs/{NAME}"

# id -> (type, entity, grain, time column, decimals after the aggregation, unit)
type Shape = tuple[str, str | None, str, str, int | None, str]
HISTORY = ("simple", "subscriber_status_history", "month", "month_start", None, "count")
USAGE_DAY = ("simple", "usage_daily", "day", "usage_date")
USAGE_MONTH = ("derived", None, "month", "usage_date")
RECHARGE_DAY = ("simple", "recharges", "day", "recharge_date")
SHARE = ("ratio", None, "month", "month_start", 4, "ratio")
SPEC_15_4: dict[str, Shape] = {
    "active_subscribers": HISTORY,
    "net_adds": HISTORY,
    "churn_rate": SHARE,
    "arpu": (*USAGE_MONTH, 2, "currency"),
    "mou": (*USAGE_MONTH, 2, "minutes"),
    "data_usage_per_subscriber": (*USAGE_MONTH, 2, "megabytes"),
    "recharge_amount": (*RECHARGE_DAY, 2, "currency"),
    "recharge_count": (*RECHARGE_DAY, None, "count"),
    "prepaid_postpaid_mix": SHARE,
}
PARTS: dict[str, Shape] = {
    "opening_active_subscribers": HISTORY,
    "churned_subscribers": HISTORY,
    "prepaid_active_subscribers": HISTORY,
    "usage_revenue": (*USAGE_DAY, 2, "currency"),
    "active_subscriber_days": (*USAGE_DAY, None, "count"),
    "calendar_days_in_month": ("simple", "usage_daily", "month", "usage_date", None, "days"),
    "average_daily_active_subscribers": (*USAGE_MONTH, 4, "count"),
    "total_voice_minutes": (*USAGE_DAY, None, "minutes"),
    "total_data_mb": (*USAGE_DAY, None, "megabytes"),
}
SHAPES = SPEC_15_4 | PARTS
RATIOS = {
    "churn_rate": ("churned_subscribers", "opening_active_subscribers"),
    "prepaid_postpaid_mix": ("prepaid_active_subscribers", "active_subscribers"),
}
DAYS = {"calendar_days_in_month", "active_subscriber_days"}
DERIVED = {
    "arpu": {"usage_revenue"} | DAYS,
    "mou": {"total_voice_minutes"} | DAYS,
    "data_usage_per_subscriber": {"total_data_mb"} | DAYS,
    "average_daily_active_subscribers": DAYS,
}
MONEY = {"usage_revenue", "recharge_amount"}

# The reference entities and the columns that the metrics and the demo migrations need.
ENTITIES: dict[str, dict[str, str]] = {
    "subscribers": {
        "subscriber_id": "integer",
        "msisdn_prefix": "string",
        "subscription_type": "string",
        "plan_code": "string",
        "activation_date": "date",
        "port_out_date": "date",
    },
    "plans": {
        "plan_code": "string",
        "plan_name": "string",
        "subscription_type": "string",
        "monthly_fee_amount": "number",
        "currency_code": "string",
    },
    "recharges": {
        "recharge_id": "integer",
        "subscriber_id": "integer",
        "recharged_at": "timestamp",
        "recharge_date": "date",
        "channel": "string",
        "amount": "number",
        "currency_code": "string",
    },
    "usage_daily": {
        "usage_date": "date",
        "subscriber_id": "integer",
        "msisdn_prefix": "string",
        "subscription_type": "string",
        "is_test_sim": "boolean",
        "voice_minutes": "integer",
        "data_mb": "integer",
        "charge_amount": "number",
        "currency_code": "string",
    },
    "subscriber_status_history": {
        "month_start": "date",
        "subscriber_id": "integer",
        "subscription_type": "string",
        "is_active_at_previous_end": "boolean",
        "is_active_at_start": "boolean",
        "is_active_at_end": "boolean",
        "churn_reason": "string",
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


# --- the pack -------------------------------------------------------------------------------------


def test_the_pack_is_stable_1_0_0_and_names_its_migrations() -> None:
    data = pack()
    assert (data["version"], data["status"], data["id_prefix"]) == ("1.0.0", "stable", "TEL")
    assert [dict(item) for item in data["depends_on"]] == [{"name": "core", "version": "^1.0"}]
    assert list(data["provides"]["evals"]) == ["TEL-001", "TEL-002", "TEL-003"]


def test_the_project_pins_the_pack() -> None:
    pins = {item["name"]: item["version"] for item in read_yaml(ROOT / "harness.yaml")["packs"]}
    assert pins[NAME] == "^1.0"


def test_the_pack_has_exactly_the_metrics_of_spec_15_4_and_their_parts() -> None:
    assert set(pack()["provides"]["metrics"]) == set(SHAPES)
    present = {path.stem for path in (ROOT / PACK / "metrics").glob("*.yaml")}
    assert present == set(SHAPES)
    assert set(METRICS) == set(SHAPES), "the second computation covers every metric"


def test_the_pack_has_the_reference_entities_of_spec_15_4_and_both_parity_profiles() -> None:
    provides = pack()["provides"]
    assert set(provides["reference_contracts"]) == set(ENTITIES)
    assert set(provides["parity_profiles"]) == {"subscriber_ratios", "usage_and_recharge"}


@pytest.mark.parametrize("name", ENTITIES)
def test_an_entity_has_the_columns_that_metrics_and_migrations_need(name: str) -> None:
    found = columns(name)
    assert {column: str(item["logicalType"]) for column, item in found.items()} == ENTITIES[name]
    assert not [column for column, item in found.items() if not item.get("description")]


def test_the_status_of_a_subscriber_is_never_unknown() -> None:
    """Not yet activated is false. A null would be neither active nor lost."""
    found = columns("subscriber_status_history")
    flags = [name for name in found if name.startswith("is_active_at_")]
    assert len(flags) == 3
    assert [name for name in flags if found[name].get("required") is not True] == []
    assert not found["churn_reason"].get("required")


@pytest.mark.parametrize("name", ENTITIES)
def test_an_entity_holds_no_personal_data(name: str) -> None:
    """D-053 and SPEC 15.6: a subscriber is a number of the system, never a phone number."""
    for column, item in columns(name).items():
        assert not re.search(r"msisdn(?!_prefix)|phone|e?mail|address|birth", column), column
        tags = {tag["property"] for tag in item.get("customProperties") or []}
        assert "harness.personalData" not in tags, column


def test_the_glossary_has_thirty_terms_or_more_in_both_languages() -> None:
    pack_checks.assert_glossary(NAME)


def test_the_pack_ships_checks_profiles_notes_and_a_readme_in_both_languages() -> None:
    pack_checks.assert_has_the_other_parts(NAME)


def test_the_pack_rules_find_nothing() -> None:
    assert (ROOT / PACK / "metrics" / "arpu.yaml").is_file(), "there is nothing to check"
    assert pack_checks.lint_findings(NAME) == []


# --- what the metrics mean ------------------------------------------------------------------------


@pytest.mark.parametrize("name", SHAPES)
def test_a_metric_has_the_kind_entity_period_and_rounding_of_its_definition(name: str) -> None:
    data = definition(name)
    kind, entity, grain, time, decimals, unit = SHAPES[name]
    assert (data["type"], data.get("entity"), data["grain"]) == (kind, entity, grain)
    assert data["time_dimension"] == time
    assert (data.get("rounding") or {}).get("decimals") == decimals
    assert data["unit"] == unit
    if name in MONEY:
        assert dict(data["currency"]) == {"column": "currency_code"}
    else:
        assert "currency" not in data
    if name in RATIOS:
        assert (data["numerator"], data["denominator"]) == RATIOS[name]
    assert not data.get("parameters"), "the definition has no switch"


@pytest.mark.parametrize("name", SHAPES)
def test_only_usage_has_a_filter_and_it_leaves_out_test_sims(name: str) -> None:
    """A filter on the history would drop the row of a month in which nobody qualifies."""
    wanted = ["not is_test_sim"] if SHAPES[name][1] == "usage_daily" else []
    assert [str(item) for item in definition(name).get("filters") or []] == wanted


@pytest.mark.parametrize("name", DERIVED)
def test_a_derived_metric_uses_simple_parts_only(name: str) -> None:
    """A part that is rounded or derived itself would round twice."""
    words = set(re.findall(r"[a-z_]+", str(definition(name)["expression"])))
    parts = words & set(SHAPES)
    assert parts == DERIVED[name]
    assert {SHAPES[part][0] for part in parts} == {"simple"}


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
            assert_expected(name, SHAPES[name][3], wrong(data["inputs"]), data, case)
        except AssertionError:
            shown = True
    assert shown, f"every fixture of {name} passes with: {mistake}"


@pytest.mark.parametrize("name", RATIOS)
def test_nobody_is_zero_and_no_denominator_is_null(name: str) -> None:
    """A month in which nobody left has a churn of 0. Without anybody to lose it is unknown."""
    zero, null, value = 0, 0, 0
    above, below = (METRICS[part] for part in RATIOS[name])
    for case, data in fixtures(name).items():
        top, bottom = above(data["inputs"]), below(data["inputs"])
        for start, shown in as_series(data["expected"], SHAPES[name][3], name).items():
            if not bottom[start]:
                assert shown is None, f"{case} {start}: nothing to divide by"
                null += 1
            elif top[start] == 0:
                assert shown == 0, f"{case} {start}: {shown}, but nobody counts"
                zero += 1
            else:
                value += 1
    assert min(zero, null, value) > 0, (zero, null, value)


def test_net_adds_can_be_negative() -> None:
    shown = [
        value
        for data in fixtures("net_adds").values()
        for value in as_series(data["expected"], "month_start", "net_adds").values()
    ]
    assert min(value for value in shown if value is not None) < 0


def test_a_month_has_28_30_and_31_days() -> None:
    """February 2026 is a parity case of TEL-001, so its length has to be right."""
    shown = {
        start[:7]: value
        for data in fixtures("calendar_days_in_month").values()
        for start, value in as_series(
            data["expected"], "usage_date", "calendar_days_in_month"
        ).items()
    }
    assert shown.get("2026-02") == 28
    assert {28, 30, 31} <= set(shown.values())


# --- through both bindings ------------------------------------------------------------------------


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[int, Done]]:
    yield pack_checks.run_groups(tmp_path_factory.mktemp("telco-pack"), NAME, sorted(SHAPES))


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_metric_passes_its_fixtures_through_both_bindings(
    runs: Results[int, Done], name: str
) -> None:
    pack_checks.assert_passed(runs, NAME, sorted(SHAPES), name)
