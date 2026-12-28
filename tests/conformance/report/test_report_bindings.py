"""Report conformance (SPEC 40.2, 12 `conformance/report`, 24 criterion 27).

Solved when: "the `excel` binding produces workbooks whose cell values equal the harness-computed
datasets", "the `evidence` binding renders with matching query results" and "`lightdash` renders
content-as-code YAML". Parametrized over the registered bindings: a new full binding runs every
test here, and no test knows which one it runs.

What a binding shows is compared twice: with the numbers of the core, as `harness report test` does,
and with those of `report_expected.py`, which were worked out by hand.
"""

from __future__ import annotations

import time
from pathlib import Path

import duckdb
import pytest
from report_expected import CHOICES, EXPECTED, problems
from report_support import (
    DATABASE,
    LANGUAGES,
    PRODUCT_FILE,
    RELATION,
    Rendered,
    Spec,
    block,
    full_bindings,
    on_disk,
    project_copy,
    read_yaml,
    render,
    rendering_bindings,
    to_text,
    tree,
)

from harness.core.report.conformance import STRUCTURE, VALUES, check_outputs

FULL = full_bindings()
ALL = rendering_bindings()


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("report") / "project")


_made: dict[tuple[str, str], Rendered] = {}


def made(project: Path, binding: str, choice: str = "default") -> Rendered:
    """One render of each binding and choice, shared by the tests of this module."""
    if (binding, choice) not in _made:
        job, results = on_disk(project, CHOICES[choice])
        out = project / "build" / "conformance" / binding / choice
        _made[binding, choice] = render(project, binding, out, job, results)
    return _made[binding, choice]


def test_the_two_binding_rule_holds_for_the_report_layer() -> None:
    assert {"excel", "evidence"} <= set(FULL)
    assert "lightdash" in ALL


@pytest.mark.parametrize("binding", ALL)
def test_a_rendered_report_passes_the_checks_of_its_binding(binding: str, project: Path) -> None:
    found = made(project, binding)
    assert found.validate() == []
    assert found.files, "nothing was rendered"
    assert {path.as_posix() for path in found.files} == set(tree(found.out)), "every file is listed"


@pytest.mark.parametrize("binding", ALL)
def test_the_same_report_renders_to_the_same_bytes(binding: str, project: Path) -> None:
    """In a folder next to the first one: a relative path to the database is then the same."""
    out = made(project, binding).out
    first = tree(out)
    time.sleep(2.1)  # a ZIP file keeps the time of its members at a step of two seconds
    job, results = on_disk(project)
    second = tree(render(project, binding, out.with_name(f"{out.name}_again"), job, results).out)
    assert sorted(first) == sorted(second)
    assert [name for name in first if first[name] != second[name]] == []


@pytest.mark.parametrize("binding", ALL)
def test_nothing_of_this_machine_is_in_a_rendered_report(binding: str, project: Path) -> None:
    """A path of the machine would make the evidence differ, and tells who rendered it."""
    home = str(Path.home()).encode()
    assert [name for name, data in tree(made(project, binding).out).items() if home in data] == []


@pytest.mark.parametrize("choice", sorted(CHOICES))
@pytest.mark.parametrize("binding", FULL)
def test_a_binding_shows_the_numbers_of_the_core(binding: str, choice: str, project: Path) -> None:
    found = made(project, binding, choice)
    assert check_outputs(found.job, found.results, found.read(), binding) == []


@pytest.mark.parametrize("choice", sorted(CHOICES))
@pytest.mark.parametrize("binding", FULL)
def test_a_binding_shows_the_numbers_worked_out_by_hand(
    binding: str, choice: str, project: Path
) -> None:
    """Nulls, accents, a negative number, empty datasets and parameters other than the defaults."""
    outputs = made(project, binding, choice).read()
    assert sorted(output.language for output in outputs) == sorted(LANGUAGES)
    for output in outputs:
        shown = {f"{item.page}/{item.name}": item for item in output.blocks}
        assert set(shown) == {*EXPECTED[choice], "overview/intro"}
        wrong = {
            path: found
            for path, wanted in EXPECTED[choice].items()
            if (found := problems(shown[path].cells, wanted))
        }
        assert wrong == {}, output.language


@pytest.mark.parametrize("binding", FULL)
def test_a_binding_has_every_page_text_and_title_in_both_languages(
    binding: str, project: Path
) -> None:
    outputs = {output.language: output for output in made(project, binding).read()}
    assert outputs["en"].title == "Sample sales"
    assert outputs["vi"].title == "Doanh số mẫu"
    texts = {
        language: next(item.text for item in output.blocks if item.name == "intro")
        for language, output in outputs.items()
    }
    assert "**sample** stores" in texts["en"]
    assert "**mẫu** ở Đà Nẵng" in texts["vi"]
    assert {output.pages for output in outputs.values()} == {("overview", "details")}


@pytest.mark.parametrize("binding", FULL)
def test_a_binding_that_shows_another_number_is_found(
    binding: str, project: Path, tmp_path: Path
) -> None:
    """Rendered from a spec with one other aggregation, checked against the right one."""

    def wrong(spec: Spec) -> None:
        block(spec, "overview/by_store")["values"][1]["aggregation"] = "max"

    right = made(project, binding)
    other = project_copy(tmp_path / "project", wrong)
    job, results = on_disk(other)
    outputs = render(other, binding, tmp_path / "out", job, results).read()
    found = check_outputs(right.job, right.results, outputs, binding)
    assert {item.rule for item in found} == {VALUES}
    assert len(found) == len(LANGUAGES)
    assert all("overview/by_store" in item.message for item in found)


@pytest.mark.parametrize("binding", FULL)
def test_a_binding_that_leaves_a_page_out_is_found(
    binding: str, project: Path, tmp_path: Path
) -> None:
    right = made(project, binding)
    other = project_copy(tmp_path / "project", lambda spec: spec["pages"].pop())
    job, results = on_disk(other)
    outputs = render(other, binding, tmp_path / "out", job, results).read()
    found = check_outputs(right.job, right.results, outputs, binding)
    assert STRUCTURE in {item.rule for item in found}


NASTY = ("=1+1", "+84 (0)", "@SUM(A1)", "<b>bold</b> & {x} | `y`", 'O\'Neil "quoted" ${1}', "007")


@pytest.mark.parametrize("binding", FULL)
def test_text_from_the_data_stays_text(binding: str, tmp_path: Path) -> None:
    """A name that looks like a formula, like markup or like a number is shown as it is."""
    root = project_copy(tmp_path / "project")
    with duckdb.connect(str(root / DATABASE)) as connection:
        for name in NASTY:
            connection.execute(
                f"insert into {RELATION} values ('2026-02-28', ?, ?, 2, 20, 10)",  # noqa: S608
                [name, name],
            )
    job, results = on_disk(root)
    found = render(root, binding, tmp_path / "out", job, results)
    assert found.validate() == []
    outputs = found.read()
    assert check_outputs(job, results, outputs, binding) == []
    for output in outputs:
        (table,) = [item for item in output.blocks if item.name == "every_sale"]
        names = {value for (_, field), value in table.cells.items() if field == "store"}
        assert set(NASTY) <= names


@pytest.mark.parametrize("binding", FULL)
def test_the_report_of_the_example_project_is_shown_right(
    binding: str, project: Path, tmp_path: Path
) -> None:
    """`docs/examples/report.yaml`: a metric dataset, a pivot with totals and a chart."""
    job, results = on_disk(project, report="rpt.retail.monthly_net_revenue")
    found = render(project, binding, tmp_path / "out", job, results)
    assert found.validate() == []
    outputs = found.read()
    assert check_outputs(job, results, outputs, binding) == []
    for output in outputs:
        (total,) = [item for item in output.blocks if item.type == "kpi"]
        assert problems(total.cells, {((), "net_revenue"): 325}) == [], "July is not in the period"


@pytest.mark.parametrize("binding", FULL)
def test_two_products_may_have_a_port_of_one_name(binding: str, tmp_path: Path) -> None:
    """A port belongs to its product: `sample_sales` of another one is another mart."""
    port = "target.telco.other-reporting/sample_sales"
    query = "select region, net_revenue from sample_sales where report_month = '2026-01'"

    def change(spec: Spec) -> None:
        spec["datasets"].append({"name": "other", "from": port, "select": query})
        shown = {"type": "table", "name": "other", "dataset": "other"}
        spec["pages"][1]["blocks"].append(shown)

    root = project_copy(tmp_path / "project", change)
    product = read_yaml(root / PRODUCT_FILE)
    product["id"], _, name = port.partition("/")
    product |= {"name": "other", "domain": "telco"}
    (first,) = [item for item in product["outputPorts"] if item["name"] == name]
    product["outputPorts"] = [{**first, "contractId": "mart.retail.monthly_net_revenue"}]
    file = root / PRODUCT_FILE
    file.with_name(f"{product['id']}.odps.yaml").write_text(to_text(product), encoding="utf-8")

    job, results = on_disk(root)
    found = render(root, binding, tmp_path / "out", job, results)
    assert found.validate() == []
    assert check_outputs(job, results, found.read(), binding) == []
    assert [row[1] for row in results.datasets["other"].rows] == [250, 100]
