"""A dataset `from: metric` reads the mart column that holds the metric (SPEC 40.1, Q-131).

Rows are added up only when the result is right. Everything else is refused: a wrong total in a
report looks just like a right one.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "report"))
sys.path.insert(0, str(ROOT / "tests" / "semantic"))

from report_support import (  # noqa: E402
    CONTRACT_FILE,
    EXAMPLES,
    PRODUCT_FILE,
    SPEC_FILE,
    files,
    overlaid,
    read_yaml,
    run,
    to_text,
)
from semantic_support import metric  # noqa: E402

from harness.core.config import load_config  # noqa: E402
from harness.core.report.job import compile_report  # noqa: E402
from harness.errors import CheckFailedError, ConfigError, HarnessError  # noqa: E402

NET_REVENUE = "retail-ecommerce/net_revenue@1"
ORDERS = "retail-ecommerce/orders_count@1"
REVENUE_MART = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
METRICS = "packs/retail-ecommerce/metrics"
ID = "rpt.retail.metrics"

type Edit = Callable[[Any], None]


def rows(
    request: Mapping[str, Any],
    *,
    contracts: Mapping[str, Edit] | None = None,
    metrics: Sequence[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """The rows of one metric dataset, after changes of contracts and with more pack metrics."""
    over = files()
    for file, change in (contracts or {}).items():
        data = YAML().load(over[file]) if file in over else read_yaml(EXAMPLES / file)
        change(data)
        over[file] = to_text(data)
    for item in metrics:
        over[f"{METRICS}/{item['id']}.yaml"] = to_text(dict(item))
    over[SPEC_FILE] = to_text(
        {
            "id": ID,
            "title_en": "Metrics",
            "title_vi": "Chỉ số",
            "owner": "retail-owner@example.com",
            "audience": ["group:retail-analysts"],
            "parameters": [{"name": "last_month", "type": "string", "default": "2026-06"}],
            "datasets": [{"name": "found", "from": "metric", "request": dict(request)}],
            "pages": [
                {
                    "name": "only",
                    "title_en": "Only",
                    "title_vi": "Duy nhất",
                    "blocks": [{"type": "table", "dataset": "found"}],
                }
            ],
            "refresh": {},
        }
    )
    job = compile_report(overlaid(over), load_config(EXAMPLES, {}), ID)
    return run(job).datasets["found"].records()


def names_metric(column: str, ref: str) -> Edit:
    """Let a column of `sample_sales` hold a metric."""

    def change(contract: Any) -> None:
        for item in contract["schema"][0]["properties"]:
            if item["name"] == column:
                item["customProperties"] = [{"property": "harness.metricRef", "value": ref}]

    return change


def renamed_month(contract: Any) -> None:
    """The mart of RET-001 with the period column `month`."""
    contract["schema"][0]["properties"][0]["name"] = "month"


def test_every_key_kept_gives_the_rows_of_the_mart() -> None:
    found = rows({"metrics": [NET_REVENUE, ORDERS], "dimensions": ["report_month", "region"]})
    assert found == [
        {"report_month": "2026-01", "region": "HCM", "net_revenue": 250, "order_count": 20},
        {"report_month": "2026-01", "region": "HN", "net_revenue": 100, "order_count": 10},
        {"report_month": "2026-02", "region": "HN", "net_revenue": -40, "order_count": 1},
        {"report_month": "2026-06", "region": "DN", "net_revenue": 15, "order_count": 2},
        {"report_month": "2026-07", "region": "HN", "net_revenue": 9999, "order_count": 99},
    ]


def test_a_dropped_region_adds_up_a_sum_and_a_count() -> None:
    found = rows({"metrics": [NET_REVENUE, ORDERS], "dimensions": ["report_month"]})
    assert found == [
        {"report_month": "2026-01", "net_revenue": 350, "order_count": 30},
        {"report_month": "2026-02", "net_revenue": -40, "order_count": 1},
        {"report_month": "2026-06", "net_revenue": 15, "order_count": 2},
        {"report_month": "2026-07", "net_revenue": 9999, "order_count": 99},
    ]


def test_filters_all_hold_before_the_rows_are_added_up() -> None:
    """An `or` in one filter must not let a row through that another filter leaves out."""
    filters = ["region = 'HN' or region = 'DN'", "report_month <= :last_month"]
    request = {"metrics": [NET_REVENUE], "dimensions": ["report_month"], "filters": filters}
    assert rows(request) == [
        {"report_month": "2026-01", "net_revenue": Decimal(100)},
        {"report_month": "2026-02", "net_revenue": Decimal(-40)},
        {"report_month": "2026-06", "net_revenue": Decimal(15)},
    ]


# --- what does not add up -------------------------------------------------------------------------


@pytest.mark.parametrize("dimensions", [["region"], []])
def test_a_dropped_period_is_refused(dimensions: list[str]) -> None:
    with pytest.raises(ConfigError, match="`report_month`"):
        rows({"metrics": [NET_REVENUE], "dimensions": dimensions})


def test_a_dropped_period_is_refused_whatever_its_name_is() -> None:
    """The mart names its key `month`, without a prefix."""
    with pytest.raises(ConfigError, match="`month`"):
        rows(
            {"metrics": [NET_REVENUE], "dimensions": ["region"]},
            contracts={REVENUE_MART: renamed_month},
        )


def test_a_dropped_date_key_is_refused_whatever_its_name_is() -> None:
    """`sold_on` is a date in the contract. Subscribers per day do not add up over days."""
    with pytest.raises(ConfigError, match="`sold_on`"):
        rows(
            {"metrics": ["retail-ecommerce/stock@1"], "dimensions": ["store"]},
            contracts={CONTRACT_FILE: names_metric("quantity", "retail-ecommerce/stock@1")},
            metrics=[STOCK],
        )


STOCK = metric("stock", "simple", measure={"agg": "sum", "expr": "order_id"})
RATIO = metric("aov", "ratio", numerator="net_revenue", denominator="orders_count")
DISTINCT = metric("customers", "simple", measure={"agg": "count_distinct", "expr": "order_id"})
LARGEST = metric("largest", "simple", measure={"agg": "max", "expr": "order_id"})
AVERAGE = metric("average", "simple", measure={"agg": "avg", "expr": "order_id"})
SMALLEST = metric("smallest", "simple", measure={"agg": "min", "expr": "order_id"})
RUNNING = metric(
    "running",
    "cumulative",
    measure={"agg": "sum", "expr": "order_id"},
    window={"value": 7, "unit": "day"},
)
NOT_ADDITIVE = {str(m["id"]): m for m in (RATIO, DISTINCT, LARGEST, AVERAGE, SMALLEST, RUNNING)}


@pytest.mark.parametrize("name", sorted(NOT_ADDITIVE))
def test_a_metric_that_does_not_add_up_is_refused_over_a_dropped_key(name: str) -> None:
    ref = f"retail-ecommerce/{name}@1"
    with pytest.raises(ConfigError, match=f"`{ref}`") as error:
        rows(
            {"metrics": [ref], "dimensions": ["sold_on"]},
            contracts={CONTRACT_FILE: names_metric("quantity", ref)},
            metrics=[NOT_ADDITIVE[name]],
        )
    assert "`store`" in str(error.value), "the message names the key to keep"


@pytest.mark.parametrize("name", sorted(NOT_ADDITIVE))
def test_a_metric_that_does_not_add_up_is_shown_at_the_grain_of_the_mart(name: str) -> None:
    ref = f"retail-ecommerce/{name}@1"
    found = rows(
        {"metrics": [ref], "dimensions": ["sold_on", "store"]},
        contracts={CONTRACT_FILE: names_metric("quantity", ref)},
        metrics=[NOT_ADDITIVE[name]],
    )
    assert [row["quantity"] for row in found] == [10, 3, 0, 4, 6, 5]


def test_one_metric_that_does_not_add_up_refuses_the_whole_request() -> None:
    """A second metric must not hide behind a first one that does add up."""

    def change(contract: Any) -> None:
        names_metric("quantity", "retail-ecommerce/stock@1")(contract)
        names_metric("cost", "retail-ecommerce/customers@1")(contract)

    refs = ["retail-ecommerce/stock@1", "retail-ecommerce/customers@1"]
    with pytest.raises(ConfigError, match="customers"):
        rows(
            {"metrics": refs, "dimensions": ["sold_on"]},
            contracts={CONTRACT_FILE: change},
            metrics=[STOCK, DISTINCT],
        )


# --- what is not there ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("request_", "text"),
    [
        ({"metrics": ["retail-ecommerce/net_revenue@2"], "dimensions": ["region"]}, "@2"),
        ({"metrics": [NET_REVENUE], "dimensions": ["report_month", "city"]}, "city"),
        ({"metrics": [NET_REVENUE], "dimensions": ["report_month"], "filters": ["x > 1"]}, "x"),
        ({"metrics": [NET_REVENUE], "dimensions": ["report_month"], "grain": "quarter"}, "grain"),
    ],
    ids=["another major version", "no such dimension", "no such filter column", "a grain"],
)
def test_a_request_that_no_port_can_answer_is_refused(request_: dict[str, Any], text: str) -> None:
    with pytest.raises(ConfigError, match=text):
        rows(request_)


def test_a_metric_in_two_ports_is_refused_and_both_are_named() -> None:
    def change(contract: Any) -> None:
        names_metric("revenue", NET_REVENUE)(contract)
        contract["schema"][0]["properties"][1]["name"] = "region"
        contract["schema"][0]["properties"][0]["name"] = "report_month"

    with pytest.raises(ConfigError, match="sample_sales") as error:
        rows(
            {"metrics": [NET_REVENUE], "dimensions": ["report_month", "region"]},
            contracts={CONTRACT_FILE: change},
        )
    assert "monthly_net_revenue" in str(error.value)


def test_a_metric_of_a_mart_without_an_output_port_is_refused() -> None:
    def change(product: Any) -> None:
        del product["outputPorts"][0]

    with pytest.raises(ConfigError, match="no output port"):
        rows(
            {"metrics": [NET_REVENUE], "dimensions": ["report_month", "region"]},
            contracts={PRODUCT_FILE: change},
        )


@pytest.mark.parametrize(
    "text",
    ["strftime(report_month, '%Y') = '2026'", "report_month > :first_month"],
    ids=["a vendor function", "a parameter that is not there"],
)
def test_a_filter_of_a_request_is_checked_like_a_dataset(text: str) -> None:
    request = {"metrics": [NET_REVENUE], "dimensions": ["report_month"], "filters": [text]}
    with pytest.raises(CheckFailedError):
        rows(request)


def test_a_filter_cannot_end_the_query() -> None:
    request = {
        "metrics": [NET_REVENUE],
        "dimensions": ["report_month"],
        "filters": ["1 = 1) union all select region, order_count from monthly_net_revenue --"],
    }
    with pytest.raises(HarnessError):
        rows(request)
