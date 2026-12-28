"""A report spec compiled into a job (SPEC 40.1): its fields, names, parameters and SQL.

Every refusal is a typed error that names the thing to fix. Nothing is guessed: a name that does not
fit, a value outside its type and SQL outside the catalog stop the report before it shows a number.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "report"))

from report_support import (  # noqa: E402
    CONTRACT_FILE,
    EVERY_BLOCK,
    EXAMPLES,
    PORT,
    RELATION,
    SPEC_FILE,
    Change,
    Spec,
    block,
    compiled,
    every_block,
    files,
    overlaid,
    run,
    shown,
    to_text,
)

from harness.core.artifacts.migration import ReportParity  # noqa: E402
from harness.core.artifacts.reporting import ReportSpec  # noqa: E402
from harness.core.config import load_config  # noqa: E402
from harness.core.report.job import compile_report  # noqa: E402
from harness.core.report.models import ReportJob  # noqa: E402
from harness.core.sql.datasets import showing  # noqa: E402
from harness.core.transform.schemas import Prefixes  # noqa: E402
from harness.errors import CheckFailedError, ConfigError, HarnessError  # noqa: E402

PIVOT = "overview/by_store"


def validated(change: Change) -> ReportSpec:
    spec = every_block()
    change(spec)
    return ReportSpec.model_validate(spec)


# --- the spec -------------------------------------------------------------------------------------


def test_the_spec_of_the_suite_is_valid() -> None:
    assert validated(lambda spec: None).id == EVERY_BLOCK


@pytest.mark.parametrize("path", ["overview/margin", "details/area"])
@pytest.mark.parametrize("part", ["numerator", "denominator"])
def test_a_ratio_needs_both_parts(path: str, part: str) -> None:
    with pytest.raises(ValidationError, match="ratio"):
        validated(lambda spec: block(spec, path).pop(part))


@pytest.mark.parametrize("part", ["numerator", "denominator"])
def test_a_ratio_of_a_pivot_needs_both_parts(part: str) -> None:
    with pytest.raises(ValidationError, match="ratio"):
        validated(lambda spec: block(spec, PIVOT)["values"][2].pop(part))


@pytest.mark.parametrize("path", ["overview/total_revenue", "details/bar"])
def test_only_a_ratio_has_a_numerator_and_a_denominator(path: str) -> None:
    with pytest.raises(ValidationError, match="ratio"):
        validated(lambda spec: block(spec, path).update(numerator="revenue", denominator="cost"))


def test_an_unknown_aggregation_or_field_is_refused() -> None:
    with pytest.raises(ValidationError):
        validated(lambda spec: block(spec, "overview/total_revenue").update(aggregation="median"))
    with pytest.raises(ValidationError):
        validated(lambda spec: block(spec, PIVOT).update(sort="revenue"))


def test_a_label_needs_both_languages() -> None:
    with pytest.raises(ValidationError):
        validated(lambda spec: spec["formatting"]["labels"]["store"].pop("vi"))


@pytest.mark.parametrize("when", ["revenue < 0", "< ten", "=1+1", "< 0 or 1"])
def test_a_condition_compares_with_a_number_and_is_no_formula(when: str) -> None:
    with pytest.raises(ValidationError):
        validated(lambda spec: spec["formatting"]["conditional"][0].update(when=when))


ENTRY: dict[str, Any] = {
    "name": "sales",
    "report": EVERY_BLOCK,
    "block": PIVOT,
    "workbook": "inventory/sources/workbooks/Doanh thu theo thang.xlsx",
    "keys": {"Region": "store"},
    "values": {"NetRevenue": "revenue"},
}
RANGE = {"sheet": "Data", "area": "A1:H10"}


@pytest.mark.parametrize("place", [{"pivot": "pvtRevenue"}, {"range": RANGE}])
def test_report_parity_names_one_place_of_the_workbook(place: dict[str, Any]) -> None:
    entry = ReportParity.model_validate(ENTRY | place)
    assert entry.gating, "a difference is an error unless the owner says otherwise"


@pytest.mark.parametrize("place", [{}, {"pivot": "pvtRevenue", "range": RANGE}])
def test_report_parity_with_no_place_or_two_is_refused(place: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        ReportParity.model_validate(ENTRY | place)


@pytest.mark.parametrize(
    "wrong",
    [
        {"keys": {}},
        {"values": {}},
        {"block": "by_store"},
        {"range": {"sheet": "Data", "area": "A:H"}},
        {"tolerance": 5},
    ],
    ids=["no key", "no value", "a block without its page", "an open range", "its own tolerance"],
)
def test_a_report_parity_entry_that_compares_too_little_is_refused(wrong: dict[str, Any]) -> None:
    place = {} if "range" in wrong else {"pivot": "pvtRevenue"}
    with pytest.raises(ValidationError):
        ReportParity.model_validate(ENTRY | place | wrong)


def test_a_difference_that_does_not_gate_needs_a_reason() -> None:
    open_entry = ENTRY | {"pivot": "pvtRevenue", "gating": False}
    with pytest.raises(ValidationError, match="reason"):
        ReportParity.model_validate(open_entry)
    kept = ReportParity.model_validate(open_entry | {"reason": "The owner accepts it."})
    assert not kept.gating


# --- the compiled job -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def job() -> ReportJob:
    return compiled()


def test_the_job_has_every_page_and_block_in_the_order_of_the_spec(job: ReportJob) -> None:
    spec = every_block()
    wanted = [f"{page['name']}/{item['name']}" for page in spec["pages"] for item in page["blocks"]]
    assert [item.path for item in job.blocks] == wanted
    assert [page.titles for page in job.pages] == [
        {"en": "Overview", "vi": "Tổng quan"},
        {"en": "Details", "vi": "Chi tiết"},
    ]
    assert (job.slug, job.titles["vi"]) == ("every_block", "Doanh số mẫu")


def test_a_block_without_a_name_gets_one_from_its_type_and_place() -> None:
    names = [item.name for item in compiled(lambda s: block(s, PIVOT).pop("name")).blocks]
    assert names[5] == "pivot_6"


def test_the_sql_reads_the_relation_and_holds_no_alias_or_parameter(job: ReportJob) -> None:
    for data in job.datasets:
        assert RELATION in data.sql.replace('"', "")
        assert ":" not in data.sql.replace("::", ""), data.sql
        assert data.source.relation == RELATION


def test_a_source_names_only_the_columns_that_the_report_reads(job: ReportJob) -> None:
    """Evidence sends its sources to the browser, so a column nobody shows must stay behind."""
    assert job.dataset("days").source.columns == ("sold_on",)
    assert job.dataset("nothing").source.columns == ("store", "quantity")


def test_the_sandbox_and_the_other_transform_binding_read_other_schemas() -> None:
    project, config = overlaid(files()), load_config(EXAMPLES, {})
    sandbox = Prefixes(outputs="sbx_x_plain_sql_", tables="sbx_x_")
    first = compile_report(project, config, EVERY_BLOCK, prefix=sandbox)
    assert {item.source.schema_name for item in first.datasets} <= {"sbx_x_marts"}
    revenue = "rpt.retail.monthly_net_revenue"
    second = compile_report(project, config, revenue, binding="dbt")
    assert second.datasets[0].source.schema_name == "sbx_dbt_marts"


def test_every_query_has_a_full_order_and_keeps_the_one_of_the_spec() -> None:
    def change(spec: Spec) -> None:
        spec["datasets"][0]["select"] += "order by quantity desc"

    order = compiled(change).dataset("sales").query.lower().rpartition("order by")[2]
    names = [part.split()[0] for part in order.split(",")]
    assert names == ["quantity", "sold_on", "store", "channel", "revenue", "cost"]


def test_labels_fall_back_to_the_column_name_and_carry_the_unit(job: ReportJob) -> None:
    assert job.label("revenue", "vi") == "Doanh thu (VND)"
    assert job.label("store", "en") == "Store"
    assert job.label("channel", "vi") == "channel"


# --- names that do not fit ------------------------------------------------------------------------


def _at(path: str, **values: Any) -> Change:
    return lambda spec: block(spec, path).update(values)


def _twice(spec: Spec) -> None:
    block(spec, PIVOT)["values"].append({"field": "revenue", "aggregation": "avg"})


def _ratio_like_a_column(spec: Spec) -> None:
    block(spec, PIVOT)["values"][2]["field"] = "quantity"


def _ratio_of_nothing(spec: Spec) -> None:
    block(spec, PIVOT)["values"][2]["denominator"] = "subscribers"


MISFITS: dict[str, tuple[Change, str]] = {
    "a dataset that is not there": (_at(PIVOT, dataset="stock"), "stock"),
    "a dataset that is not there, with filters": (_at("details/shops", dataset="stock"), "stock"),
    "a row field that is not selected": (_at(PIVOT, rows=["region"]), "region"),
    "a column field that is not selected": (_at(PIVOT, columns=["month"]), "month"),
    "a table column that is not selected": (_at("details/every_sale", columns=["tax"]), "tax"),
    "a kpi of nothing": (_at("overview/total_revenue", value="tax"), "tax"),
    "a chart of nothing": (_at("details/bar", y="tax"), "tax"),
    "a series that is not selected": (_at("details/bar", series="region"), "region"),
    "a part of a ratio that is not selected": (_ratio_of_nothing, "subscribers"),
    "a ratio with the name of a column": (_ratio_like_a_column, "quantity"),
    "a value twice": (_twice, "revenue"),
    "a field in the rows and the columns": (_at(PIVOT, columns=["store"]), "store"),
    "a pivot without keys": (_at(PIVOT, rows=[], columns=[]), "by_store"),
    "two blocks of one name": (_at("overview/margin", name="intro"), "intro"),
    "a format of nothing": (lambda s: s["formatting"]["numbers"].update(tax="0"), "tax"),
    "a label of nothing": (
        lambda s: s["formatting"]["labels"].update(tax={"en": "Tax", "vi": "Thuế"}),
        "tax",
    ),
    "a condition on nothing": (
        lambda s: s["formatting"].update(
            conditional=[{"column": "tax", "when": "< 0", "style": "bad"}]
        ),
        "tax",
    ),
    "options without a column": (
        lambda s: s["parameters"][0].update(allowed_values_from="days"),
        "allowed_values_from",
    ),
    "options of no dataset": (
        lambda s: s["parameters"][0].update(allowed_values_from="weeks.sold_on"),
        "weeks.sold_on",
    ),
    "options of no column": (
        lambda s: s["parameters"][0].update(allowed_values_from="days.day"),
        "days.day",
    ),
    "options that the parameter filters itself": (
        lambda s: s["parameters"][0].update(allowed_values_from="sales.sold_on"),
        "sales",
    ),
}


@pytest.mark.parametrize("name", sorted(MISFITS))
def test_names_that_do_not_fit_are_refused(name: str) -> None:
    change, text = MISFITS[name]
    with pytest.raises(ConfigError) as error:
        compiled(change)
    assert f"`{text}" in str(error.value) or f"{text}`" in str(error.value), str(error.value)


def test_two_pages_or_two_datasets_of_one_name_are_refused() -> None:
    """The second one would hide the first: `report_parity` names a block by `<page>/<block>`."""

    def pages(spec: Spec) -> None:
        spec["pages"][1]["name"] = "overview"

    def datasets(spec: Spec) -> None:
        spec["datasets"].append(spec["datasets"][0] | {"select": "select store from sample_sales"})

    for change, name in ((pages, "overview"), (datasets, "sales")):
        with pytest.raises(HarnessError, match=name):
            compiled(change)


def test_two_parameters_of_one_name_are_refused() -> None:
    def change(spec: Spec) -> None:
        spec["parameters"].append({"name": "until", "type": "date", "default": "2026-03-31"})

    with pytest.raises(HarnessError, match="until"):
        compiled(change)


def test_options_may_depend_on_a_parameter_whose_name_only_starts_the_same() -> None:
    """`:until_year` is no use of `:until`."""

    def change(spec: Spec) -> None:
        spec["parameters"].append({"name": "until_quantity", "type": "integer", "default": 0})
        spec["datasets"][1]["select"] += " where quantity >= :until_quantity"

    assert compiled(change).parameters[0].options == ("days", "sold_on")


def test_an_unknown_report_or_environment_is_a_usage_error() -> None:
    with pytest.raises(ConfigError, match=EVERY_BLOCK):
        compiled(report="rpt.retail.nothing")
    with pytest.raises(ConfigError, match="staging"):
        compile_report(overlaid(files()), load_config(EXAMPLES, {}), EVERY_BLOCK, "staging")


def test_a_spec_that_is_not_valid_names_its_file() -> None:
    with pytest.raises(ConfigError, match=SPEC_FILE):
        compiled(lambda spec: spec.pop("title_vi"))


# --- parameters -----------------------------------------------------------------------------------


def _value(kind: str, given: Any) -> Any:
    def change(spec: Spec) -> None:
        default = {"boolean": True, "timestamp": "2026-01-01T00:00:00", "string": "a"}
        spec["parameters"].append(
            {"name": "extra", "type": kind, "default": default.get(kind, "2026-01-01")}
            if kind not in ("integer", "number")
            else {"name": "extra", "type": kind, "default": 1}
        )

    return compiled(change, {"extra": given}).parameters[-1].value


@pytest.mark.parametrize(
    ("kind", "given", "wanted"),
    [
        ("string", "Đà Nẵng", "Đà Nẵng"),
        ("integer", "20", 20),
        ("integer", 20, 20),
        ("number", "0.5", 0.5),
        ("boolean", "false", False),
        ("boolean", True, True),
        ("date", "2026-06-30", "2026-06-30"),
        ("timestamp", "2026-06-30T23:30:00", "2026-06-30 23:30:00"),
    ],
)
def test_a_parameter_value_may_come_as_text(kind: str, given: Any, wanted: Any) -> None:
    """The command line gives text, and a manifest gives YAML values."""
    found = _value(kind, given)
    assert (found, type(found)) == (wanted, type(wanted))


@pytest.mark.parametrize(
    ("kind", "given"),
    [
        ("integer", "ten"),
        ("integer", "1.5"),
        ("integer", True),
        ("number", "NaN"),
        ("number", "Infinity"),
        ("number", "1,5"),
        ("boolean", "yes"),
        ("date", "2026-02-30"),
        ("date", "30/06/2026"),
        ("timestamp", "noon"),
        ("string", None),
        ("date", ""),
    ],
)
def test_a_value_of_another_type_is_refused(kind: str, given: Any) -> None:
    with pytest.raises(ConfigError, match="`extra`"):
        _value(kind, given)


def test_an_unknown_parameter_is_refused_and_the_known_ones_are_named() -> None:
    with pytest.raises(ConfigError, match="`month`") as error:
        compiled(parameters={"month": "2026-01"})
    assert "until" in str(error.value)


def test_a_parameter_without_a_default_is_refused() -> None:
    with pytest.raises(ConfigError, match="`min_quantity`"):
        compiled(lambda spec: spec["parameters"][1].pop("default"))


def test_the_job_keeps_the_chosen_value_and_the_default() -> None:
    chosen = compiled(parameters={"min_quantity": "4"}).parameters[1]
    assert (chosen.value, chosen.default) == (4, 0)


def test_a_text_value_cannot_leave_its_literal() -> None:
    """A reader types the value, so it must never become SQL."""

    def change(spec: Spec) -> None:
        spec["parameters"].append({"name": "shop", "type": "string", "default": "Hà Nội"})
        spec["datasets"][0]["select"] += " and store = :shop"

    evil = "x' or 'a' = 'a"
    assert run(compiled(change, {"shop": evil})).datasets["sales"].rows == ()
    assert len(run(compiled(change)).datasets["sales"].rows) == 2


# --- SQL ------------------------------------------------------------------------------------------


def _select(text: str) -> Change:
    def change(spec: Spec) -> None:
        spec["datasets"][2]["select"] = text

    return change


REFUSED_SQL = {
    "a vendor function": "select store, strftime(sold_on, '%Y') as quantity from sample_sales",
    "a clock": "select store, quantity from sample_sales where sold_on < current_date",
    "templating": "select store, quantity from {{ ref('sample_sales') }}",
    "a physical table": "select store, quantity from dev_marts.mart_sample_sales",
    "another relation": "select store, quantity from monthly_net_revenue",
    "every column": "select * from sample_sales",
    "a parameter that is not there": "select store, quantity from sample_sales where cost > :low",
    "a column that is not there": "select store, quantity_net as quantity from sample_sales",
    "a column without a name": "select store, quantity, count(*) from sample_sales group by 1, 2",
    "a name twice": "select store, quantity, cost as quantity from sample_sales",
    "no select": "delete from sample_sales",
    "two statements": "select store, quantity from sample_sales; select 1 as x",
}


@pytest.mark.parametrize("name", sorted(REFUSED_SQL))
def test_sql_outside_the_catalog_and_the_contract_is_refused(name: str) -> None:
    with pytest.raises(CheckFailedError):
        compiled(_select(REFUSED_SQL[name]))


REFUSED_FILTERS = {
    "a vendor function": "strftime(sold_on, '%Y') = '2026'",
    "a clock": "sold_on < current_date",
    "a column that is not selected": "region = 'HN'",
    "a parameter that is not there": "quantity > :low",
    "a second statement": "quantity > 3; drop table sample_sales",
    "a subquery": "quantity > (select max(quantity) from dev_marts.mart_sample_sales)",
    "templating": "store = '{{ store }}'",
}


@pytest.mark.parametrize("name", sorted(REFUSED_FILTERS))
def test_a_filter_of_a_pivot_is_checked_like_the_sql_of_a_dataset(name: str) -> None:
    """NEU-002 holds for `filters` too, and a wrong name is found before anything runs."""
    with pytest.raises(HarnessError):
        compiled(lambda s: block(s, "details/shops").update(filters=[REFUSED_FILTERS[name]]))


def test_two_filters_hold_both_also_when_one_has_an_or() -> None:
    def change(spec: Spec) -> None:
        filters = ["store = 'Hà Nội' or store = 'Đà Nẵng'", "quantity > 3"]
        block(spec, "details/shops")["filters"] = filters

    assert [key for (key,) in shown(change)["details/shops"].down] == ["Hà Nội"]


@pytest.mark.parametrize("source", ["in.sales.orders", f"{PORT}s", "target.retail.nothing/x"])
def test_a_dataset_reads_an_output_port_of_a_target_product_only(source: str) -> None:
    change: Callable[[Spec], None] = lambda spec: spec["datasets"][0].update({"from": source})  # noqa: E731
    with pytest.raises(HarnessError):
        compiled(change)


@pytest.mark.parametrize(
    ("select", "names"),
    [
        ("store as shop, quantity", {"shop"}),
        ("concat(store, 'x') as code, store", {"code", "store"}),
        ("count(store) as stores, quantity", set()),
        ("quantity, revenue", set()),
    ],
)
def test_a_new_name_does_not_uncover_a_masked_column(select: str, names: set[str]) -> None:
    text = f"select {select} from sample_sales"  # noqa: S608
    assert showing(text, {"store"}) == names


def test_personal_data_is_hidden_in_a_report() -> None:
    """The ratio and the list of a parameter show the same values."""
    over = files()
    contract = YAML(typ="safe").load(over[CONTRACT_FILE])
    (column,) = [c for c in contract["schema"][0]["properties"] if c["name"] == "revenue"]
    column["customProperties"] = [{"property": "harness.personalData", "value": True}]
    over[CONTRACT_FILE] = to_text(contract)
    job = compile_report(overlaid(over), load_config(EXAMPLES, {}), EVERY_BLOCK)
    assert {"revenue", "margin"} <= job.hidden
    assert "quantity" not in job.hidden
    assert compiled().hidden == frozenset()
