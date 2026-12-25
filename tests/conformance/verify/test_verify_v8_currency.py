"""V8 for a metric that converts money, on a mart that reads no rates (D-038, D-054).

The mart of the example project adds dong and reads no input that implements the rate entity, so it
converts nothing. V8 must still compare the fixtures whose amounts are dong already, and skip the
ones in another currency: a V8 that refuses the metric, or one that no longer compares anything,
would both be wrong. A mart that does convert is checked with MKT-001, in
`tests/parity/test_verify_root_mkt001.py`.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "semantic"))

from currency_rows import RATES, build, rate  # noqa: E402
from estate_project import Results, parallel  # noqa: E402
from semantic_support import (  # noqa: E402
    PACK,
    Done,
    add_metric,
    example_copy,
    fixture,
    harness,
    order,
    read_yaml,
    replace_in,
    write_yaml,
)

MART_SQL = "transforms/mart/retail/mart_monthly_net_revenue.sql"
MART_CONTRACT = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
INPUT_CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
ORDERS = f"{PACK}/reference-contracts/orders.odcs.yaml"
METRIC = "net_revenue_vnd"
REF = f"retail-ecommerce/{METRIC}@1"
DAY = "2026-02-05"


def sold(number: int, amount: int, code: str) -> dict[str, Any]:
    """An order in a currency, 10 percent VAT included."""
    return order(number, DAY, amount) | {"currency_code": code}


def converted_metric(root: Path) -> None:
    """The mart's revenue column names a metric that converts to dong; the orders are in dong."""
    build(root, {})
    contract = read_yaml(root / ORDERS)
    contract["schema"][0]["properties"].append({"name": "currency_code", "logicalType": "string"})
    write_yaml(root / ORDERS, contract)
    replace_in(
        root / INPUT_CONTRACT, "tax_rate: {const: 0.10}", "tax_rate: {const: 0.10}, "
        "currency_code: {const: VND}",
    )  # fmt: skip
    data = read_yaml(root / PACK / "metrics" / "net_revenue.yaml")
    convert = {"to": "VND", "entity": RATES, "rate_type": "FIRST_DAY", "rate_date": "month_start"}
    data.update(id=METRIC, currency={"column": "currency_code", "convert": convert})
    in_dong = fixture(
        "Dong only: (110000 + 55000) / 1.1 = 150000. The rate is there and not needed.",
        [sold(1, 110000, "VND"), sold(2, 55000, "VND")],
        [{"order_date": DAY, METRIC: 150000}],
    )
    in_dollars = fixture(
        "Dollars only: 11 / 1.1 * 26000 = 260000. The input of the mart is in dong.",
        [sold(1, 11, "USD")],
        [{"order_date": DAY, METRIC: 260000}],
    )
    unknown = fixture(
        "An order without a value: the day is empty, as a month without a rate would be.",
        [sold(1, 11, "VND") | {"gross_amount_incl_tax": None}],
        [{"order_date": DAY, METRIC: None}],
    )
    for data_of in (in_dong, in_dollars, unknown):
        data_of["inputs"][RATES] = [rate("2026-02-01", 26000)]
    add_metric(root, data, {"in_dong": in_dong, "in_dollars": in_dollars, "unknown": unknown})
    replace_in(root / MART_CONTRACT, "value: retail-ecommerce/net_revenue@1", f"value: {REF}")


def changed_formula(root: Path) -> None:
    converted_metric(root)
    replace_in(root / MART_SQL, "gross_amount / 1.1", "gross_amount")


def null_is_zero(root: Path) -> None:
    converted_metric(root)
    replace_in(root / MART_SQL, "gross_amount / 1.1", "coalesce(gross_amount, 0) / 1.1")


SCENARIOS: dict[str, Callable[[Path], None]] = {
    "converted metric": converted_metric,
    "changed formula": changed_formula,
    "null is zero": null_is_zero,
}


@pytest.fixture(scope="module")
def outcomes(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Results[str, Done]]:
    folder = tmp_path_factory.mktemp("verify-v8-currency")

    def run(name: str) -> Done:
        root = example_copy(folder / name.replace(" ", "-"))
        SCENARIOS[name](root)
        return harness(root, "verify", "RET-001", "--steps", "V8")

    yield parallel({name: (lambda name=name: run(name)) for name in SCENARIOS})


def v8(done: Done) -> dict[str, Any]:
    assert done.code in (0, 1), done.text
    (found,) = [step for step in done.data["steps"] if step["id"] == "V8"]
    return dict(found)


def test_a_mart_without_rates_is_compared_with_the_amounts_it_can_read(
    outcomes: Results[str, Done],
) -> None:
    found = v8(outcomes["converted metric"])
    assert found["status"] == "pass", found
    assert found["findings"] == []
    note = str(found["note"])
    assert re.search(rf"{re.escape(REF)} in_dollars", note), "the skipped case is named"
    assert f"{REF} in_dong" not in note, "a case in dong needs no rate"


def test_a_wrong_mart_still_fails_on_those_amounts(outcomes: Results[str, Done]) -> None:
    found = v8(outcomes["changed formula"])
    assert found["status"] == "fail", found
    named = [f for f in found["findings"] if f["rule"] == "V8/fixture" and REF in f["message"]]
    assert len(named) == 1, found["findings"]
    assert "in_dong" in named[0]["message"]


def test_a_mart_with_0_where_the_metric_has_no_value_fails(outcomes: Results[str, Done]) -> None:
    found = v8(outcomes["null is zero"])
    assert found["status"] == "fail", found
    named = [f for f in found["findings"] if f["rule"] == "V8/fixture" and REF in f["message"]]
    assert len(named) == 1, found["findings"]
    assert "unknown" in named[0]["message"]
