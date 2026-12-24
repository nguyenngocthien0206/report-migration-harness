"""V8 metric conformance (SPEC 11, Appendix A, D-054). Solved when: "A changed mart formula fails V8
before V9".

Runs `harness verify RET-001 --steps V8` on copies of the example project, which has
`harness.metricRef` on both mart measures, an `in.*` contract implementing
`retail-ecommerce/orders@1` with a `harness.columnMap` (and the constant `tax_rate: {const: 0.10}`),
and fixtures. V8 needs no
build: the transform chain runs as canonical SQL on each fixture mapped onto the `in.*` input, and
the mart column is compared with the fixture at fixture-total level. It also runs each metric
through the semantic bindings like `harness metrics test`.

The root migrations name the metrics of the root retail pack since `industry-packs`: their V8 is
checked in `test_verify_ret001.py`, `test_verify_negative.py` and in
`tests/parity/test_verify_root*.py`.
A mart without `harness.metricRef` still skips V8 and says why, checked here.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "semantic"))

from semantic_support import (  # noqa: E402
    PACK,
    Done,
    add_fixture,
    add_metric,
    example_copy,
    fixture,
    harness,
    metric,
    order,
    read_yaml,
    replace_in,
    write_yaml,
)

MIGRATION = "RET-001"
EVIDENCE = "migrations/RET-001-monthly-net-revenue/evidence/summary.json"
MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
MART_CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
MART_SPEC = "transforms/mart/retail/mart_monthly_net_revenue.transform.yaml"
INPUT_CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
NET = "retail-ecommerce/net_revenue@1"
ORDERS = "retail-ecommerce/orders_count@1"
NET_CASES = ("basic", "pending_and_cancelled", "rounding_after_sum")
ORDER_CASES = ("basic", "pending_and_cancelled", "no_orders")
WORKERS = 4


# --- the scenarios: each one a copy of the example project with one change ------------------------


def pristine(root: Path) -> None:
    """No change."""


def changed_formula(root: Path) -> None:
    """VAT is no longer taken out: the mart gives the gross amount (quirk `VAT /1.1`)."""
    replace_in(root / MART_SQL, "gross_amount / 1.1", "gross_amount")


def changed_count(root: Path) -> None:
    """The order count doubles; net revenue is untouched."""
    replace_in(root / MART_SQL, "count(*) as order_count", "count(*) * 2 as order_count")


def cancelled_kept(root: Path) -> None:
    """The cancelled filter is dropped (Appendix D: filters)."""
    replace_in(root / MART_SQL, "where order_status <> 'cancelled'\n    and not", "where not")


def unknown_metric(root: Path) -> None:
    replace_in(root / MART_CONTRACT, f"value: {NET}", "value: retail-ecommerce/nope@1")


def no_implementer(root: Path) -> None:
    """No `in.*` input implements `retail-ecommerce/orders@1` any more."""
    replace_in(
        root / INPUT_CONTRACT,
        "  - property: harness.implementsReference\n    value: retail-ecommerce/orders@1\n",
        "",
    )


def other_tax_rate(root: Path) -> None:
    """A fixture with 8 percent VAT cannot be bound: the input maps `tax_rate` to 0.10."""
    add_fixture(
        root,
        "net_revenue",
        "other_tax_rate",
        fixture(
            "8 percent VAT: 108000 / 1.08 = 100000.",
            [order(1, "2026-02-01", 108000, tax_rate=0.08)],
            [{"order_date": "2026-02-01", "net_revenue": 100000}],
        ),
    )


def binding_disagrees_with_fixture(root: Path) -> None:
    """Expected 277.4: the mart's 277 is within 1 (rounding: half a unit for the mart row and for
    the expected row); the bindings' 277 is not within the fixture's own tolerance 0."""
    replace_in(
        root / PACK / "metrics/fixtures/net_revenue/rounding_after_sum.yaml",
        "net_revenue: 277}",
        "net_revenue: 277.4}",
    )


def major_mismatch(root: Path) -> None:
    """The input claims major 2 of a reference contract at version 1.0.0."""
    replace_in(
        root / INPUT_CONTRACT,
        "value: retail-ecommerce/orders@1",
        "value: retail-ecommerce/orders@2",
    )


def unread_implementer(root: Path) -> None:
    """A second `in.*` contract implements `orders`, but the mart does not read it."""
    text = (root / INPUT_CONTRACT).read_text(encoding="utf-8")
    copy = root / "catalog/contracts/input/in.sales.orders_eu.odcs.yaml"
    copy.write_text(text.replace("id: in.sales.orders\n", "id: in.sales.orders_eu\n"), "utf-8")


def two_implementers(root: Path) -> None:
    """The mart reads two inputs that implement `orders`: rows would count twice."""
    unread_implementer(root)
    replace_in(
        root / MART_SPEC,
        "  orders: in.sales.orders\n",
        "  orders: in.sales.orders\n  eu: in.sales.orders_eu\n",
    )


def non_additive(root: Path) -> None:
    """`order_count` points to a count_distinct metric: comparable only on a one-row mart."""
    measure = {"agg": "count_distinct", "expr": "order_id"}
    filters = ["status <> 'cancelled'", "not is_deleted"]
    add_metric(
        root,
        metric("distinct_orders", "simple", measure=measure, filters=filters),
        {
            "one_region": fixture(
                "Two orders in HN: one mart row, 2.",
                [order(1, "2026-02-01"), order(2, "2026-02-01")],
                [{"order_date": "2026-02-01", "distinct_orders": 2}],
            ),
            "two_regions": fixture(
                "One order in HN, one in HCM: two mart rows, not comparable at this grain.",
                [order(1, "2026-02-01"), order(2, "2026-02-01", region="HCM")],
                [{"order_date": "2026-02-01", "distinct_orders": 2}],
            ),
        },
    )
    replace_in(
        root / MART_CONTRACT, f"value: {ORDERS}", "value: retail-ecommerce/distinct_orders@1"
    )


def no_metric_ref(root: Path) -> None:
    """No column of the mart names a metric any more."""
    data = read_yaml(root / MART_CONTRACT)
    removed = 0
    for column in data["schema"][0]["properties"]:
        entries = column.get("customProperties") or []
        kept = [entry for entry in entries if entry["property"] != "harness.metricRef"]
        removed += len(entries) - len(kept)
        if kept:
            column["customProperties"] = kept
        elif entries:
            del column["customProperties"]
    assert removed == 2
    write_yaml(root / MART_CONTRACT, data)


SCENARIOS: dict[str, Callable[[Path], None]] = {
    item.__name__: item
    for item in (
        pristine,
        changed_formula,
        changed_count,
        cancelled_kept,
        unknown_metric,
        no_implementer,
        other_tax_rate,
        binding_disagrees_with_fixture,
        major_mismatch,
        unread_implementer,
        two_implementers,
        non_additive,
        no_metric_ref,
    )
}


@dataclass(frozen=True, slots=True)
class Outcome:
    root: Path
    done: Done

    @property
    def data(self) -> dict[str, Any]:
        assert "Traceback" not in self.done.text, self.done.text
        assert self.done.code in (0, 1), f"exit {self.done.code}: {self.done.text}"
        return self.done.data

    @property
    def v8(self) -> dict[str, Any]:
        found: dict[str, Any] = next(s for s in self.data["steps"] if s["id"] == "V8")
        return found

    def findings(self, rule: str | None = None) -> list[dict[str, Any]]:
        return [f for f in self.v8["findings"] if rule is None or f["rule"] == rule]

    @property
    def note(self) -> str:
        return str(self.v8.get("note") or "")


def run_scenario(folder: Path, name: str) -> Outcome:
    root = example_copy(folder / name)
    SCENARIOS[name](root)
    return Outcome(root, harness(root, "verify", MIGRATION, "--steps", "V8"))


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Outcome]]:
    folder = tmp_path_factory.mktemp("verify-v8")
    with ThreadPoolExecutor(WORKERS) as pool:
        futures = {name: pool.submit(run_scenario, folder, name) for name in SCENARIOS}
        yield {name: future.result() for name, future in futures.items()}


def about(findings: list[dict[str, Any]], ref: str) -> list[dict[str, Any]]:
    return [f for f in findings if ref in f["message"]]


def number(value: int) -> re.Pattern[str]:
    """A number as a message may print it: 150000, 150000.0, 150000.000000."""
    return re.compile(rf"(?<![\d.]){value}(\.0+)?(?!\.?\d)")


# --- the original project passes ------------------------------------------------------------------


def test_v8_passes_on_the_example_project_without_a_build(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["pristine"]
    assert found.done.code == 0, found.done.text
    statuses = {s["id"]: s["status"] for s in found.data["steps"]}
    assert statuses["V8"] == "pass", found.v8
    assert statuses["V5"] == "skipped", "V8 must not need the build"
    assert found.findings() == []
    assert not (found.root / ".local" / "target.duckdb").exists()


def test_v8_writes_its_result_into_the_evidence(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["pristine"]
    written = json.loads((found.root / EVIDENCE).read_text(encoding="utf-8"))
    assert written == found.data
    assert found.v8["name"] == "metric conformance"


def test_v8_comes_before_v9_in_the_evidence(outcomes: dict[str, Outcome]) -> None:
    order_of = [s["id"] for s in outcomes["pristine"].data["steps"]]
    assert order_of.index("V8") < order_of.index("V9")
    assert order_of.index("V7") < order_of.index("V8")


def test_v8_says_which_semantic_bindings_it_ran(outcomes: dict[str, Outcome]) -> None:
    note = outcomes["pristine"].note
    assert "sql_views" in note
    assert "metricflow" in note


def test_fixtures_without_the_constant_column_are_still_compared(
    outcomes: dict[str, Outcome],
) -> None:
    """The orders_count fixtures leave `tax_rate` out (null), which the metric never reads; they
    must still check the mart, or V8 would pass whatever the mart counts."""
    note = outcomes["pristine"].note
    assert not [case for case in ORDER_CASES if f"{ORDERS} {case}" in note], note


# --- Solved when: a changed mart formula fails V8 -------------------------------------------------


def test_a_changed_mart_formula_fails_v8_with_a_fixture_finding(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["changed_formula"]
    assert found.done.code == 1, found.done.text
    assert found.v8["status"] == "fail"
    named = about(found.findings("V8/fixture"), NET)
    failed = {case for case in NET_CASES for f in named if re.search(rf"\b{case}\b", f["message"])}
    assert failed == set(NET_CASES), named
    assert about(found.findings("V8/fixture"), ORDERS) == []
    assert found.findings("V8/binding") == [], "the metric itself did not change"


def test_the_fixture_finding_names_metric_case_column_expected_and_actual(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["changed_formula"]
    (basic,) = [
        f for f in about(found.findings("V8/fixture"), NET) if re.search(r"\bbasic\b", f["message"])
    ]
    message = basic["message"]
    assert "net_revenue" in message
    assert number(150000).search(message), message  # 110000 / 1.1 + 55000 / 1.1
    assert number(165000).search(message), message  # 110000 + 55000
    assert basic["severity"] == "error"
    assert basic["hint"]
    assert basic["location"]


def test_a_changed_count_fails_only_the_count_metric(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["changed_count"]
    assert found.v8["status"] == "fail"
    named = about(found.findings("V8/fixture"), ORDERS)
    assert any(re.search(r"\bbasic\b", f["message"]) for f in named), named
    assert not any("no_orders" in f["message"] for f in named), "0 * 2 is still 0"
    assert about(found.findings("V8/fixture"), NET) == []


def test_keeping_cancelled_orders_fails_the_fixture_that_has_them(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["cancelled_kept"]
    assert found.v8["status"] == "fail"
    failing = found.findings("V8/fixture")
    assert failing
    kept = ("pending_and_cancelled", "no_orders")  # the fixtures with cancelled orders
    assert all(any(case in f["message"] for case in kept) for f in failing), failing
    assert about(failing, NET) and about(failing, ORDERS)


# --- V8/metric ------------------------------------------------------------------------------------


def test_a_metric_ref_to_an_unknown_metric_fails_v8(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["unknown_metric"]
    assert found.v8["status"] == "fail"
    named = about(found.findings("V8/metric"), "retail-ecommerce/nope")
    assert named, found.findings()
    assert "net_revenue" in named[0]["message"]
    assert about(found.findings("V8/fixture"), ORDERS) == []


def test_an_entity_no_input_implements_fails_v8(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["no_implementer"]
    assert found.v8["status"] == "fail"
    named = found.findings("V8/metric")
    assert named, found.findings()
    assert any("orders" in f["message"] for f in named), named


# --- constants of the column map (D-054) ----------------------------------------------------------


def test_a_fixture_that_contradicts_a_constant_is_skipped_with_a_note(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["other_tax_rate"]
    assert found.v8["status"] == "pass", found.v8
    assert found.findings("V8/fixture") == []
    note = found.note
    assert "other_tax_rate" in note, note
    assert "const" in note, note
    assert "tax_rate" in note, note


# --- V8/binding -----------------------------------------------------------------------------------


def test_a_binding_that_misses_a_fixture_fails_v8_with_a_binding_finding(
    outcomes: dict[str, Outcome],
) -> None:
    """The mart (one row, rounding: tolerance 1) matches 277.4; the bindings, at tolerance 0,
    do not."""
    found = outcomes["binding_disagrees_with_fixture"]
    assert found.v8["status"] == "fail"
    named = about(found.findings("V8/binding"), NET)
    assert any("rounding_after_sum" in f["message"] for f in named), found.findings()
    for binding in ("sql_views", "metricflow"):
        assert any(binding in f["message"] for f in named), (binding, named)
    assert found.findings("V8/fixture") == [], "277 is within 1 of 277.4"


# --- metrics that do not add up -------------------------------------------------------------------


def test_a_non_additive_metric_is_compared_on_a_one_row_mart_only(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["non_additive"]
    assert found.v8["status"] == "pass", found.v8
    assert found.findings("V8/fixture") == []
    note = found.note
    assert "retail-ecommerce/distinct_orders@1 two_regions" in note, note
    assert "retail-ecommerce/distinct_orders@1 one_region" not in note, note


# --- which inputs implement the entity (spec-guardian, 2026-12-23) -------------------------------


def test_an_input_with_another_major_than_the_reference_contract_fails_v8(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["major_mismatch"]
    assert found.v8["status"] == "fail"
    named = found.findings("V8/metric")
    assert any("orders@2" in f["message"] and "1.0.0" in f["message"] for f in named), named


def test_an_implementer_the_mart_does_not_read_is_ignored(outcomes: dict[str, Outcome]) -> None:
    found = outcomes["unread_implementer"]
    assert found.v8["status"] == "pass", found.v8
    assert found.findings() == []


def test_two_inputs_of_the_mart_implementing_one_entity_fail_v8(
    outcomes: dict[str, Outcome],
) -> None:
    found = outcomes["two_implementers"]
    assert found.v8["status"] == "fail"
    named = found.findings("V8/metric")
    assert any("in.sales.orders_eu" in f["message"] for f in named), named


# --- nothing to check -----------------------------------------------------------------------------


def test_a_mart_without_a_metric_ref_skips_v8_with_a_note(outcomes: dict[str, Outcome]) -> None:
    """Moved here from the root migrations, which name their metrics since `industry-packs`."""
    found = outcomes["no_metric_ref"]
    assert found.v8["status"] == "skipped", found.v8
    assert found.findings() == []
    assert "harness.metricRef" in found.note, found.note
