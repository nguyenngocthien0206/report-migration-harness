"""The Lightdash content as code of a report, without a server (SPEC 40.2, 24 criterion 27, Q-029).

Solved when: "`lightdash` renders content-as-code YAML". `test_report_bindings.py` renders every
binding. Here the files are read back and their numbers are held against the ones worked out by hand
in `report_expected.py`. Lightdash writes its own queries, so some blocks do not fit; one rule holds
for all of them: a block shows its right numbers, or `unsupported.yaml` names it with the reason.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from report_expected import CHOICES, EXPECTED, problems
from report_support import (
    LANGUAGES,
    PORT,
    Change,
    Rendered,
    Spec,
    block,
    on_disk,
    project_copy,
    read_yaml,
    render,
    to_text,
)
from ruamel.yaml import YAML

from harness.core.report.conformance import (
    MISSING,
    STRUCTURE,
    check_outputs,
    differences,
)

BINDING = "lightdash"
FILTERED = "details/shops"  # a pivot with filters of its own; Lightdash has no place for them
MODEL = "dbt/mart_sample_sales.yml"
CHART = "lightdash/charts/every-block-en-overview-by-store.yml"
DASHBOARD = "lightdash/dashboards/every-block-vi.yml"
CONFIG = "lightdash.config.yml"


def written(root: Path, out: Path, parameters: Mapping[str, Any] | None = None) -> Rendered:
    job, results = on_disk(root, parameters)
    return render(root, BINDING, out, job, results)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("lightdash") / "project")


@pytest.fixture(scope="module")
def right(project: Path, tmp_path_factory: pytest.TempPathFactory) -> Rendered:
    return written(project, tmp_path_factory.mktemp("lightdash-out"))


@pytest.fixture
def copied(right: Rendered, tmp_path: Path) -> Rendered:
    """The rendered files, to be damaged."""
    out = tmp_path / "out"
    shutil.copytree(right.out, out)
    return Rendered(right.root, right.binding, right.job, right.results, out, right.files)


def unsupported(found: Rendered) -> dict[str, str]:
    """The blocks that `unsupported.yaml` names, with the reasons."""
    path = found.out / "unsupported.yaml"
    if not path.exists():
        return {}
    return {str(item["item"]): str(item["reason"]) for item in read_yaml(path)["unsupported"]}


def wrong(found: Rendered) -> dict[str, list[str]]:
    """The blocks of both dashboards that show other numbers than the core computed."""
    return {
        path: problems
        for output in found.read()
        for item in output.blocks
        if (path := f"{item.page}/{item.name}") not in unsupported(found) and item.type != "text"
        if (problems := differences(found.results.views[path].cells, item.cells))
    }


# --- the numbers ----------------------------------------------------------------------------------


@pytest.mark.parametrize("choice", sorted(CHOICES))
def test_the_files_show_the_numbers_worked_out_by_hand(
    choice: str, project: Path, tmp_path: Path
) -> None:
    """Every kind of block, for the default parameters and for others."""
    found = written(project, tmp_path / "out", CHOICES[choice])
    assert set(unsupported(found)) == {FILTERED}
    outputs = found.read()
    assert sorted(output.language for output in outputs) == sorted(LANGUAGES)
    for output in outputs:
        assert output.pages == ("overview", "details")
        shown = {f"{item.page}/{item.name}": item for item in output.blocks}
        assert set(shown) == {*EXPECTED[choice], "overview/intro"}
        differ = {
            path: listed
            for path, wanted in EXPECTED[choice].items()
            if path != FILTERED and (listed := problems(shown[path].cells, wanted))
        }
        assert differ == {}, output.language


def test_the_reader_can_choose_another_value(right: Rendered) -> None:
    """The files hold the parameters themselves and not the values of one run."""
    for output in right.read(CHOICES["other"]):
        shown = {f"{item.page}/{item.name}": item for item in output.blocks}
        for path in ("overview/total_revenue", "overview/margin", "overview/by_store"):
            assert problems(shown[path].cells, EXPECTED["other"][path]) == []


def test_titles_and_texts_are_there_in_both_languages(right: Rendered) -> None:
    outputs = {output.language: output for output in right.read()}
    assert (outputs["en"].title, outputs["vi"].title) == ("Sample sales", "Doanh số mẫu")
    texts = {
        language: next(item.text for item in output.blocks if item.name == "intro")
        for language, output in outputs.items()
    }
    assert "**sample** stores" in texts["en"]
    assert "**mẫu** ở Đà Nẵng" in texts["vi"]


KINDS = {
    "overview-total-revenue": ("big_number", None),
    "overview-by-store": ("table", None),
    "overview-by-day": ("cartesian", "bar"),
    "details-every-sale": ("table", None),
    "details-line": ("cartesian", "line"),
    "details-area": ("cartesian", "line"),
    "details-bar": ("cartesian", "bar"),
    "details-share": ("pie", None),
    "details-points": ("cartesian", "scatter"),
}


@pytest.mark.parametrize("name", KINDS)
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_block_becomes_the_chart_of_its_kind(name: str, language: str, right: Rendered) -> None:
    chart = read_yaml(right.out / f"lightdash/charts/every-block-{language}-{name}.yml")
    kind, drawn = KINDS[name]
    assert chart["chartConfig"]["type"] == kind
    if drawn is None:
        return
    config = chart["chartConfig"]["config"]
    series = config["eChartsConfig"]["series"]
    assert {one["type"] for one in series} == {drawn}
    assert all(("areaStyle" in one) is (name == "details-area") for one in series)
    assert config["layout"]["flipAxes"] is (name == "details-bar"), "a bar lies, a column stands"


def test_every_chart_belongs_to_one_dashboard(right: Rendered) -> None:
    """A chart that no tile shows, or a tile without its chart, is a hole in the dashboard."""
    charts = {path.stem for path in (right.out / "lightdash" / "charts").glob("*.yml")}
    shown = Counter(
        str(tile["properties"]["chartSlug"])
        for language in LANGUAGES
        for tile in read_yaml(right.out / f"lightdash/dashboards/every-block-{language}.yml")[
            "tiles"
        ]
        if tile["type"] == "saved_chart"
    )
    assert shown == dict.fromkeys(charts, 1)


# --- the schemas ----------------------------------------------------------------------------------


def damage(found: Rendered, name: str, change: Change) -> None:
    data = read_yaml(found.out / name)
    change(data)
    (found.out / name).write_text(to_text(data), encoding="utf-8")


def dimension(data: Spec) -> Spec:
    """The dimension `revenue` of the dbt file."""
    (column,) = [item for item in data["models"][0]["columns"] if item["name"] == "revenue"]
    found: Spec = column["config"]["meta"]
    return found


BROKEN: dict[str, tuple[str, Change]] = {
    "a chart without its table": (CHART, lambda data: data.pop("tableName")),
    "a chart type that is not there": (
        CHART,
        lambda data: data["chartConfig"].update(type="gauge2"),
    ),
    "a limit that is text": (CHART, lambda data: data["metricQuery"].update(limit="all")),
    "a dashboard without tiles": (DASHBOARD, lambda data: data.pop("tiles")),
    "a tile type that is not there": (
        DASHBOARD,
        lambda data: data["tiles"][0].update(type="picture"),
    ),
    "a dimension type that is not there": (
        MODEL,
        lambda data: dimension(data)["dimension"].update(type="money"),
    ),
    "a metric type that is not there": (
        MODEL,
        lambda data: dimension(data)["metrics"]["sum_revenue"].update(type="total"),
    ),
    "a parameter without a label": (
        CONFIG,
        lambda data: data["parameters"]["every_block_until"].pop("label"),
    ),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_file_that_breaks_its_schema_is_caught(name: str, copied: Rendered) -> None:
    assert copied.validate() == []
    file, change = BROKEN[name]
    damage(copied, file, change)
    found = copied.validate()
    assert found
    assert {item.location for item in found} == {Path(file).name}
    assert {item.severity for item in found} == {"error"}


@pytest.mark.parametrize("file", [CHART, DASHBOARD, MODEL, CONFIG])
def test_a_file_that_is_no_yaml_is_caught(file: str, copied: Rendered) -> None:
    (copied.out / file).write_text("name: [", encoding="utf-8")
    assert [item.location for item in copied.validate()] == [Path(file).name]


@pytest.mark.parametrize("folder", ["lightdash/charts", "lightdash/dashboards", "dbt"])
def test_a_folder_without_files_is_caught(folder: str, copied: Rendered) -> None:
    shutil.rmtree(copied.out / folder)
    assert copied.validate()


def test_dbt_reads_the_same_values(right: Rendered, tmp_path: Path) -> None:
    """dbt reads YAML 1.1, where a bare `OFF`, `yes` or `no` is a boolean.

    The file is read that way, written again with nothing left to guess, and checked again.
    """
    out = tmp_path / "out"
    shutil.copytree(right.out, out)
    old = YAML(typ="safe", pure=True)
    old.version = (1, 1)
    data = old.load((out / MODEL).read_text(encoding="utf-8"))
    (out / MODEL).write_text(to_text(data), encoding="utf-8")
    again = Rendered(right.root, right.binding, right.job, right.results, out, right.files)
    assert again.validate() == []


# --- a wrong file gives wrong numbers -------------------------------------------------------------


def test_the_files_are_right_before_they_are_damaged(right: Rendered) -> None:
    assert wrong(right) == {}


def test_another_metric_type_changes_the_numbers(copied: Rendered) -> None:
    damage(
        copied,
        MODEL,
        lambda data: dimension(data)["metrics"]["sum_revenue"].update(type="max"),
    )
    assert copied.validate() == [], "a schema cannot see it"
    found = wrong(copied)
    assert {"overview/total_revenue", "overview/margin", "overview/by_store"} <= set(found)
    assert "details/line" not in found, "it shows the quantity"


def test_a_dropped_filter_changes_the_numbers(copied: Rendered) -> None:
    """March comes in, which the default parameters leave out."""
    damage(copied, CHART, lambda data: data["metricQuery"].update(filters={}))
    assert copied.validate() == []
    assert set(wrong(copied)) == {"overview/by_store"}


def test_a_condition_that_lost_a_parameter_changes_the_numbers(copied: Rendered) -> None:
    def change(data: Spec) -> None:
        for column in data["models"][0]["columns"]:
            more = column["config"]["meta"].get("additional_dimensions") or {}
            if "every_block_sales_rows" in more:
                more["every_block_sales_rows"]["sql"] = "${TABLE}.quantity >= 0"

    damage(copied, MODEL, change)
    assert copied.validate() == []
    assert "overview/total_revenue" in wrong(copied)


def test_totals_that_are_switched_off_are_missing(copied: Rendered) -> None:
    damage(
        copied, CHART, lambda data: data["chartConfig"]["config"].update(showRowCalculation=False)
    )
    assert set(wrong(copied)) == {"overview/by_store"}


# --- right numbers, or named in `unsupported.yaml` ------------------------------------------------

LABELS = {"label_en": "Extra", "label_vi": "Thêm"}
KPI = {"type": "kpi", "name": "extra", "aggregation": "sum", **LABELS}
GROUPED = "select store, sum(revenue) as money, sum(cost) as spent from sample_sales group by store"


def adding(extra: Spec, sql: str | None = None) -> Change:
    """One more block, on a dataset of its own when `sql` is given."""

    def change(spec: Spec) -> None:
        shown = {"dataset": "extra", **extra} if sql else extra
        if sql:
            spec["datasets"].append({"name": "extra", "from": PORT, "select": sql})
        spec["pages"][1]["blocks"].append(shown)

    return change


def table(sql: str, *columns: str) -> Change:
    more = {"columns": list(columns)} if columns else {}
    return adding({"type": "table", "name": "extra", **more}, sql)


def clashing(spec: Spec) -> None:
    """`overview/x_y` and `overview_x/y` are two blocks, with one name in small letters."""
    spec["pages"][0]["blocks"].append(
        {**KPI, "name": "x_y", "dataset": "sales", "value": "cost"},
    )
    spec["pages"].append(
        {
            "name": "overview_x",
            "title_en": "More",
            "title_vi": "Thêm nữa",
            "blocks": [{**KPI, "name": "y", "dataset": "sales", "value": "quantity"}],
        }
    )


RATIO = {"aggregation": "ratio", "denominator": "cost"}
FITTING: dict[str, Change] = {
    "a table in falling order": table(
        "select store, sold_on, revenue from sample_sales"
        " where revenue is not null order by revenue desc"
    ),
    "a condition with or": table(
        "select store, sold_on from sample_sales where quantity > 5 or store = 'Đà Nẵng'"
    ),
    "distinct rows": table("select distinct store from sample_sales"),
    "a new name for a column": table(
        "select store, revenue as money from sample_sales where revenue is not null"
    ),
    "a sum of sums": adding({**KPI, "value": "money"}, GROUPED),
    "a ratio of sums": adding(
        {**KPI, "value": "rate", **RATIO, "numerator": "money", "denominator": "spent"}, GROUPED
    ),
    "counts and averages with totals": adding(
        {
            "type": "pivot",
            "name": "extra",
            "dataset": "sales",
            "rows": ["store"],
            "columns": ["channel"],
            "values": [
                {"field": "revenue", "aggregation": "avg"},
                {"field": "quantity", "aggregation": "count"},
            ],
            "totals": {"rows": True, "columns": True},
        }
    ),
}
UNFITTING: dict[str, Change] = {
    "an average of sums": adding({**KPI, "value": "money", "aggregation": "avg"}, GROUPED),
    "a count of sums": adding({**KPI, "value": "money", "aggregation": "count"}, GROUPED),
    "a sum on an axis": adding(
        {
            "type": "chart",
            "name": "extra",
            "chart": "bar",
            "x": "money",
            "y": "spent",
            "aggregation": "sum",
        },
        GROUPED,
    ),
    "a computed column": table("select store, sold_on, quantity * 2 as twice from sample_sales"),
    "having": table(
        "select store, sum(cost) as c from sample_sales group by store having sum(cost) > 0"
    ),
    "a limit": table("select store, sold_on from sample_sales order by sold_on, store limit 2"),
}
EITHER: dict[str, Change] = {
    "an order by the old name": table(
        "select store, revenue as money from sample_sales"
        " where revenue is not null order by revenue desc"
    ),
    "an order by a column that is not selected": table(
        "select store, sold_on from sample_sales where revenue is not null order by quantity desc"
    ),
    "an order by a column that is not shown": table(
        "select store, sold_on, revenue from sample_sales"
        " where revenue is not null order by revenue desc",
        "store",
        "sold_on",
    ),
    "rows that are equal in the shown columns": table(
        "select store, sold_on from sample_sales", "store"
    ),
    "a condition on a new name": table(
        "select store, sold_on, revenue as money from sample_sales where money > 3"
    ),
    "two ratios of one name": adding(
        {**KPI, "dataset": "sales", "value": "margin", **RATIO, "numerator": "quantity"}
    ),
    "a ratio with the name of a metric": adding(
        {**KPI, "dataset": "sales", "value": "sum_revenue", **RATIO, "numerator": "quantity"}
    ),
    "two blocks with one slug": clashing,
}


def with_change(change: Change, tmp_path: Path) -> Rendered:
    return written(project_copy(tmp_path / "project", change), tmp_path / "out")


@pytest.mark.parametrize("name", FITTING)
def test_a_block_that_fits_shows_its_numbers(name: str, tmp_path: Path) -> None:
    found = with_change(FITTING[name], tmp_path)
    assert found.validate() == []
    assert set(unsupported(found)) == {FILTERED}
    assert wrong(found) == {}


@pytest.mark.parametrize("name", UNFITTING)
def test_a_block_that_does_not_fit_is_named(name: str, tmp_path: Path) -> None:
    """Its place says so on the dashboard, and the other blocks are there."""
    found = with_change(UNFITTING[name], tmp_path)
    assert found.validate() == []
    reasons = unsupported(found)
    assert set(reasons) == {FILTERED, "details/extra"}
    assert all(len(reason) > 10 for reason in reasons.values())
    assert wrong(found) == {}
    for output in found.read():
        (extra,) = [item for item in output.blocks if item.name == "extra"]
        assert "Lightdash" in extra.text
        assert extra.missing == reasons["details/extra"]
        assert not extra.cells


@pytest.mark.parametrize("name", EITHER)
def test_a_block_shows_its_numbers_or_is_named(name: str, tmp_path: Path) -> None:
    found = with_change(EITHER[name], tmp_path)
    assert found.validate() == []
    assert wrong(found) == {}
    for output in found.read():
        shown = [(item.page, item.name) for item in output.blocks]
        assert shown == [(item.page, item.name) for item in found.job.blocks]


def test_a_named_block_is_a_note_and_any_other_gap_an_error(copied: Rendered) -> None:
    """`harness report test` passes with the note, and a chart lost in silence still fails."""

    def found() -> list[tuple[str, str]]:
        outputs = copied.read()
        checked = check_outputs(copied.job, copied.results, outputs, BINDING, partial=True)
        return [(item.rule, item.severity) for item in checked]

    assert found() == [(MISSING, "warning")] * 2
    path = copied.out / "layout.json"
    layout = json.loads(path.read_text("utf-8"))
    layout["missing"] = {}
    path.write_text(json.dumps(layout), encoding="utf-8")
    assert (STRUCTURE, "error") in found()


def test_a_report_without_such_a_block_has_no_list(tmp_path: Path) -> None:
    def fitting(spec: Spec) -> None:
        block(spec, FILTERED).pop("filters")

    found = with_change(fitting, tmp_path)
    assert not (found.out / "unsupported.yaml").exists()
    assert wrong(found) == {}


def test_the_name_of_a_store_cannot_leave_its_quotes(tmp_path: Path) -> None:
    """A text parameter with a quote and with the signs that Lightdash replaces."""
    name = "O'Neil ${TABLE} ${lightdash.parameters.every_block_until}"

    def change(spec: Spec) -> None:
        spec["parameters"].append({"name": "shop", "type": "string", "default": "Hà Nội"})
        table("select store, sold_on from sample_sales where store = :shop")(spec)

    root = project_copy(tmp_path / "project", change)
    found = written(root, tmp_path / "out", {"shop": name})
    assert found.validate() == []
    assert wrong(found) == {}
    assert found.results.views["details/extra"].cells == {}
