"""`check_outputs` catches a binding that shows something else than the spec (SPEC 40.2).

The output of a binding without a mistake gives no finding. Each test then changes one thing, as a
wrong binding would, and expects exactly the finding for it.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "report"))

from report_expected import at  # noqa: E402
from report_support import EVERY_BLOCK, compiled, faithful, run  # noqa: E402

from harness.core.report.conformance import MISSING, STRUCTURE, VALUES, check_outputs  # noqa: E402
from harness.core.report.models import ReportJob, Results  # noqa: E402
from harness.interfaces import Finding, ReportOutput, ShownBlock, ShownData  # noqa: E402

PIVOT = "overview/by_store"
HANOI = at(store="Hà Nội")
type Tamper = Callable[[ReportOutput], ReportOutput]


@pytest.fixture(scope="module")
def made() -> tuple[ReportJob, Results]:
    job = compiled()
    return job, run(job)


def on_block(path: str, change: Callable[[ShownBlock], ShownBlock]) -> Tamper:
    """A change of one block."""

    def tamper(output: ReportOutput) -> ReportOutput:
        assert path in [f"{item.page}/{item.name}" for item in output.blocks]
        return replace(
            output,
            blocks=tuple(
                change(item) if f"{item.page}/{item.name}" == path else item
                for item in output.blocks
            ),
        )

    return tamper


def on_cells(path: str, change: Callable[[dict[Any, Any]], None]) -> Tamper:
    """A change of the cells of one block."""

    def tamper(block: ShownBlock) -> ShownBlock:
        cells = dict(block.cells)
        change(cells)
        assert cells != dict(block.cells), "the test changes nothing"
        return replace(block, cells=cells)

    return on_block(path, tamper)


def findings(made: tuple[ReportJob, Results], tamper: Tamper) -> list[Finding]:
    """What is found when only the English output is wrong."""
    job, results = made
    vietnamese, english = faithful(job, results)
    return check_outputs(job, results, [vietnamese, tamper(english)], "excel")


def test_the_output_of_a_right_binding_has_no_finding(made: tuple[ReportJob, Results]) -> None:
    job, results = made
    assert check_outputs(job, results, faithful(job, results), "excel") == []


@pytest.mark.parametrize(("partial", "severity"), [(False, "error"), (True, "warning")])
def test_a_block_that_the_binding_cannot_show_is_named(
    partial: bool, severity: str, made: tuple[ReportJob, Results]
) -> None:
    """Only a binding that renders and is never compared by V14 may leave a block out."""
    job, results = made
    reason = "the tool has no cross table."

    def leave_out(block: ShownBlock) -> ShownBlock:
        return ShownBlock(block.page, block.name, block.type, text="Not here.", missing=reason)

    outputs = [on_block(PIVOT, leave_out)(item) for item in faithful(job, results)]
    found = check_outputs(job, results, outputs, "excel", partial=partial)
    assert [(item.rule, item.severity) for item in found] == [(MISSING, severity)] * 2
    assert all(PIVOT in item.message and reason in item.message for item in found)


def test_a_binding_that_only_renders_must_still_show_right_numbers(
    made: tuple[ReportJob, Results],
) -> None:
    job, results = made
    vietnamese, english = faithful(job, results)
    wrong = on_cells(PIVOT, lambda cells: cells.clear())(english)
    found = check_outputs(job, results, [vietnamese, wrong], "excel", partial=True)
    assert [(item.rule, item.severity) for item in found] == [(VALUES, "error")]


def _less(cells: dict[Any, Any], *places: Any) -> None:
    for address in [key for key in cells if key[0] in places]:
        del cells[address]


def _extra_row(cells: dict[Any, Any]) -> None:
    cells[(at(store="Huế"), "quantity")] = 0


def _extra_table_row(cells: dict[Any, Any]) -> None:
    cells[((("#", "5"),), "store")] = "Huế"


def _swapped_rows(cells: dict[Any, Any]) -> None:
    """The same rows in another order: the reader of a ranked table sees another report."""
    for name in ("store", "sold_on", "channel", "quantity", "revenue"):
        first, second = ((("#", "1"),), name), ((("#", "2"),), name)
        cells[first], cells[second] = cells[second], cells[first]


def _summed_ratio(cells: dict[Any, Any]) -> None:
    days = ("2026-01-31", "2026-02-28")
    parts = [cells[(at(store="Hà Nội", sold_on=day), "margin")] for day in days]
    cells[(HANOI, "margin")] = sum(parts, Decimal(0))


WRONG_VALUES: dict[str, tuple[str, Callable[[dict[Any, Any]], None], str]] = {
    "one cell": (PIVOT, lambda c: c.update({(HANOI, "quantity"): 15}), "store=Hà Nội"),
    "a sign": (PIVOT, lambda c: c.update({((), "revenue"): Decimal("-1150.25")}), "total"),
    "a cent": (PIVOT, lambda c: c.update({((), "revenue"): Decimal("1150.26")}), "1150.26"),
    "a number as text": (PIVOT, lambda c: c.update({(HANOI, "quantity"): "14 pcs"}), "14 pcs"),
    "a null shown as zero": (PIVOT, lambda c: c.update({(at(store="Cần Thơ"), "revenue"): 0}), "0"),
    "a zero shown as empty": (
        PIVOT,
        lambda c: c.update({(at(store="Cần Thơ"), "quantity"): None}),
        "empty",
    ),
    "a total of a ratio that is a sum": (PIVOT, _summed_ratio, "margin"),
    "a missing row": (PIVOT, lambda c: _less(c, at(store="Đà Nẵng")), "store=Đà Nẵng"),
    "a missing grand total": (PIVOT, lambda c: _less(c, ()), "total"),
    "an extra row": (PIVOT, _extra_row, "Huế"),
    "a missing row of a table": ("details/every_sale", lambda c: _less(c, (("#", "4"),)), "#=4"),
    "an extra row of a table": ("details/every_sale", _extra_table_row, "Huế"),
    "rows of a table in another order": ("details/every_sale", _swapped_rows, "#=1"),
    "a row in an empty table": (
        "details/empty_table",
        lambda c: c.update({((("#", "1"),), "store"): "No data"}),
        "No data",
    ),
    "a kpi": ("overview/margin", lambda c: c.update({((), "margin"): 1}), "margin"),
    "a point of a chart": (
        "overview/by_day",
        lambda c: _less(c, at(store="Hà Nội", sold_on="2026-01-31")),
        "Hà Nội",
    ),
    "text without its accents": (
        "details/every_sale",
        lambda c: c.update({((("#", "1"),), "store"): "Ha Noi"}),
        "Ha Noi",
    ),
}


@pytest.mark.parametrize("name", sorted(WRONG_VALUES))
def test_a_wrong_number_is_found_in_its_block_and_language(
    name: str, made: tuple[ReportJob, Results]
) -> None:
    path, change, text = WRONG_VALUES[name]
    found = findings(made, on_cells(path, change))
    assert [(item.rule, item.severity) for item in found] == [(VALUES, "error")]
    message = found[0].message
    assert path in message and text in message, message
    assert "(en)" in message and "excel" in message
    assert found[0].hint and found[0].location == EVERY_BLOCK


def test_many_wrong_cells_are_counted(made: tuple[ReportJob, Results]) -> None:
    def change(cells: dict[Any, Any]) -> None:
        for address in cells:
            cells[address] = -7

    (found,) = findings(made, on_cells(PIVOT, change))
    assert "30 cells" in found.message, "ten places with three values"


def _without(path: str) -> Tamper:
    def tamper(output: ReportOutput) -> ReportOutput:
        kept = [item for item in output.blocks if f"{item.page}/{item.name}" != path]
        return replace(output, blocks=tuple(kept))

    return tamper


def _doubled(output: ReportOutput) -> ReportOutput:
    return replace(output, blocks=(*output.blocks, output.blocks[-1]))


def _reversed_blocks(output: ReportOutput) -> ReportOutput:
    return replace(output, blocks=tuple(reversed(output.blocks)))


def _parameters(**values: Any) -> Tamper:
    return lambda output: replace(output, parameters=values)


WRONG_STRUCTURE: dict[str, tuple[Tamper, str]] = {
    "the title of the other language": (lambda o: replace(o, title="Doanh số mẫu"), "title"),
    "a missing page": (lambda o: replace(o, pages=("overview",)), "pages"),
    "an extra page": (lambda o: replace(o, pages=(*o.pages, "notes")), "notes"),
    "pages in another order": (lambda o: replace(o, pages=("details", "overview")), "pages"),
    "a missing block": (_without(PIVOT), "blocks"),
    "a block twice": (_doubled, "blocks"),
    "blocks in another order": (_reversed_blocks, "blocks"),
    "a chart shown as a table": (
        on_block("details/bar", lambda b: replace(b, type="table")),
        "details/bar",
    ),
    "a missing parameter": (_parameters(until="2026-02-28"), "min_quantity"),
    "another value of a parameter": (_parameters(until="2026-03-31", min_quantity=0), "until"),
}


@pytest.mark.parametrize("name", sorted(WRONG_STRUCTURE))
def test_a_wrong_structure_is_found(name: str, made: tuple[ReportJob, Results]) -> None:
    tamper, text = WRONG_STRUCTURE[name]
    found = findings(made, tamper)
    assert {item.rule for item in found} == {STRUCTURE}, found
    assert text in found[0].message


def test_a_wrong_text_is_found_and_another_line_break_is_not(
    made: tuple[ReportJob, Results],
) -> None:
    path = "overview/intro"
    wrong = findings(made, on_block(path, lambda b: replace(b, text="Doanh số")))
    assert len(wrong) == 1 and path in wrong[0].message
    wrapped = on_block(path, lambda b: replace(b, text=b.text.replace(" ", "\n", 1)))
    assert findings(made, wrapped) == []


@pytest.mark.parametrize("kept", [(), (0,), (1,), (0, 1, 1), (0, 0)])
def test_every_language_is_there_once(
    kept: tuple[int, ...], made: tuple[ReportJob, Results]
) -> None:
    job, results = made
    both = faithful(job, results)
    found = check_outputs(job, results, [both[index] for index in kept], "excel")
    assert {item.rule for item in found} == {STRUCTURE}
    assert "language" in found[0].message


# --- titles and data sheets -----------------------------------------------------------------------


def _titled(path: str, **titles: str) -> Tamper:
    return on_block(path, lambda b: replace(b, labels={**b.labels, **titles}))


def test_swapped_column_titles_are_found(made: tuple[ReportJob, Results]) -> None:
    """The numbers are right, and the reader takes quantities for money."""
    labels = {b.name: b.labels for b in faithful(*made)[1].blocks}["every_sale"]
    swap = _titled("details/every_sale", revenue=labels["quantity"], quantity=labels["revenue"])
    found = " ".join(item.message for item in findings(made, swap))
    assert "`revenue`" in found and "`quantity`" in found


def test_a_block_without_a_title_is_found(made: tuple[ReportJob, Results]) -> None:
    for path in ("details/every_sale", "overview/total_revenue", "details/line", PIVOT):
        (found,) = findings(made, on_block(path, lambda b: replace(b, labels={})))
        assert path in found.message and "title" in found.message


def _on_data(change: Callable[[ShownData], ShownData | None]) -> Tamper:
    def tamper(output: ReportOutput) -> ReportOutput:
        assert output.datasets is not None
        data = {
            name: change(item) if name == "sales" else item
            for name, item in output.datasets.items()
        }
        return replace(output, datasets={name: item for name, item in data.items() if item})

    return tamper


WRONG_DATA: dict[str, Callable[[ShownData], ShownData | None]] = {
    "a wrong number": lambda d: replace(d, rows=((*d.rows[0][:-1], 123456789), *d.rows[1:])),
    "a lost row": lambda d: replace(d, rows=d.rows[1:]),
    "an extra row": lambda d: replace(d, rows=(*d.rows, d.rows[0])),
    "titles in another order": lambda d: replace(d, titles=tuple(reversed(d.titles))),
    "a lost column": lambda d: replace(d, titles=d.titles[1:]),
    "no sheet": lambda d: None,
}


@pytest.mark.parametrize("name", sorted(WRONG_DATA))
def test_wrong_data_next_to_right_blocks_is_found(
    name: str, made: tuple[ReportJob, Results]
) -> None:
    (found,) = findings(made, _on_data(WRONG_DATA[name]))
    assert found.rule == VALUES and "sales" in found.message


def test_hidden_values_are_in_no_message(made: tuple[ReportJob, Results]) -> None:
    """Findings go into the committed evidence (Q-084)."""
    job, results = made
    hidden = replace(job, hidden=frozenset({"store", "revenue"}))

    def change(cells: dict[Any, Any]) -> None:
        for address in cells:
            cells[address] = -7

    data = _on_data(lambda d: replace(d, rows=tuple((*row[:-1], -7) for row in d.rows)))
    for tamper in (on_cells(PIVOT, change), on_cells("details/every_sale", change), data):
        outputs = [tamper(item) for item in faithful(job, results)]
        text = " ".join(item.message for item in check_outputs(hidden, results, outputs, "excel"))
        assert "Nội" not in text and "1000.5" not in text
        assert "***" in text or tamper is data
