"""`harness.columnMap` (SPEC Appendix A, D-054): a plain string is a column, a constant an object.

The input contract of the example project maps the reference entity `orders` onto its columns and
gives `tax_rate` as `{const: 0.10}`. Wrong values of a `harness.*` property are CON-001 findings,
as for every other property of a contract; unknown columns are V2/reference findings.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.lint import lint

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

INPUT = "catalog/contracts/input/in.sales.orders.odcs.yaml"
CONSTANT = "tax_rate: {const: 0.10}"


def findings_at(project: Path, file: str) -> list[tuple[str, str, str]]:
    return [
        (f.rule, f.location, f.message)
        for f in lint(project).findings
        if f.location.partition(":")[0] == file
    ]


def test_example_column_map_with_a_constant_passes(project: Path) -> None:
    assert CONSTANT in (project / INPUT).read_text("utf-8")
    assert findings_at(project, INPUT) == []
    assert lint(project).passed


@pytest.mark.parametrize(
    ("old", "typo", "real"),
    [
        ("region: region_code", "region: region_cod", "region_code"),
        ("status: order_status", "status: order_stat", "order_status"),
        ("gross_amount_incl_tax: gross_amount", "gross_amount_incl_tax: gros_amount",
         "gross_amount"),
    ],
)  # fmt: skip
def test_misspelled_column_is_reported_at_the_column_map_line(
    edit: Edit, expect_finding: Expect, old: str, typo: str, real: str
) -> None:
    line = edit(INPUT, old, typo)
    column = typo.partition(": ")[2]
    expect_finding(INPUT, "V2/reference", f"There is no column `{column}`.", real, line=line)


def test_misspelled_column_gives_one_finding(project: Path, edit: Edit) -> None:
    edit(INPUT, "region: region_code", "region: region_cod")
    found = [f for f in lint(project).findings if "region_cod`" in f.message]
    assert len(found) == 1
    assert "region_code" in found[0].hint


@pytest.mark.parametrize(
    "column",
    [
        "net_revenue",  # a column of the mart contract, not of this one
        "sales_order",  # a table name, not a column
        "stg_salesdb__sales_order",  # the schema object of this contract, not a column
        "Region_Code",  # case matters
    ],
)
def test_column_of_another_contract_or_object_is_reported(
    edit: Edit, expect_finding: Expect, column: str
) -> None:
    line = edit(INPUT, "region: region_code", f"region: {column}")
    expect_finding(INPUT, "V2/reference", f"There is no column `{column}`.", line=line)


def test_every_column_of_the_contract_may_be_mapped(project: Path, edit: Edit) -> None:
    """Columns from flow and block style entries, also ones the example does not map yet."""
    edit(INPUT, "status: order_status,", "status: order_status, customer: customer_id, "
         "at: ordered_at,")  # fmt: skip
    assert findings_at(project, INPUT) == []


@pytest.mark.parametrize(
    "constant",
    ["{const: 'VND'}", "{const: 1}", "{const: true}", "{const: 0}", "{const: region_cod}"],
)
def test_constant_passes_and_is_never_read_as_a_column(
    project: Path, edit: Edit, constant: str
) -> None:
    edit(INPUT, CONSTANT, f"tax_rate: {constant}")
    assert findings_at(project, INPUT) == []


@pytest.mark.parametrize(
    "value",
    [
        "0.10",  # a bare number: it would be ambiguous with a column if it were a string
        "1",
        "true",
        "{const: 0.10, x: 1}",  # no other keys
        "{value: 0.10}",  # the key is `const`
        "{}",
        "{const: null}",
        "{const: [0.10]}",
        "[region_code]",
    ],
)
def test_wrong_column_map_value_is_a_schema_error(
    edit: Edit, expect_finding: Expect, value: str
) -> None:
    line = edit(INPUT, CONSTANT, f"tax_rate: {value}")
    expect_finding(INPUT, "CON-001", "harness.columnMap", "tax_rate", line=line)
