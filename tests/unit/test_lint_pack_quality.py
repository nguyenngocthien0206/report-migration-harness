"""Quality rules that run a pack check (Q-059): `{type: custom, engine: harness, implementation}`.

Lint checks that the check exists, that `columns` maps exactly the columns the check reads to
columns of the same schema object, and that `params` sets only parameters the check declares.
Rules of other engines are left alone: verify V7 reports them as not run.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.lint import lint

type Edit = Callable[[str, str, str], int]
type Expect = Callable[..., None]

MART = "catalog/contracts/target/mart.retail.monthly_net_revenue.odcs.yaml"
CHECK = "packs/retail-ecommerce/checks/amount_not_negative.yaml"
# A synthetic pack check with one input, written into the copy of the example project.
CHECK_TEXT = """\
id: amount_not_negative
title_en: Amounts are not negative
title_vi: Số tiền không âm
description_en: Returns the rows whose amount is below the floor.
description_vi: Trả về các dòng có số tiền nhỏ hơn mức sàn.
severity: error
inputs:
  checked: {amount: number}
params:
  floor: {type: number, default: 0, description: Smallest accepted amount.}
sql: |
  select amount from checked where amount < :floor
examples:
  - description: One amount below zero.
    inputs:
      checked:
        - {amount: 1}
        - {amount: -1}
    violations: 1
"""
ANCHOR = "      - {id: mart_rev_rows, type: library, metric: rowCount, mustBeGreaterThan: 0, "
VALID = (
    "      - {id: mart_rev_not_negative, type: custom, engine: harness, implementation: "
    "{check: retail-ecommerce/amount_not_negative, columns: {amount: net_revenue}, "
    "params: {floor: 0}}, severity: error}\n"
)


def add_rule(project: Path, edit: Edit, rule: str) -> int:
    (project / CHECK).write_text(CHECK_TEXT, encoding="utf-8")
    return edit(MART, ANCHOR, rule + ANCHOR)


def at(project: Path, file: str) -> list[tuple[str, str]]:
    return [
        (f.rule, f.message) for f in lint(project).findings if f.location.partition(":")[0] == file
    ]


def test_a_rule_that_names_a_pack_check_and_its_columns_passes(project: Path, edit: Edit) -> None:
    add_rule(project, edit, VALID)
    assert at(project, MART) == []


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("retail-ecommerce/amount_not_negative", "retail-ecommerce/amount_not_negativ",
         "There is no pack check `retail-ecommerce/amount_not_negativ`."),
        ("retail-ecommerce/amount_not_negative", "amount_not_negative",
         "There is no pack check `amount_not_negative`."),
        ("retail-ecommerce/amount_not_negative", "core/amount_not_negative",
         "There is no pack check `core/amount_not_negative`."),
        ("columns: {amount: net_revenue}", "columns: {amount: net_revenu}",
         "There is no column of this object `net_revenu`."),
        ("columns: {amount: net_revenue}", "columns: {value: net_revenue}",
         "`columns` maps ['value']; pack check `retail-ecommerce/amount_not_negative` reads "
         "['amount']."),
        ("columns: {amount: net_revenue}", "columns: {amount: net_revenue, other: region}",
         "`columns` maps ['amount', 'other']"),
        ("columns: {amount: net_revenue}", "columns: {}", "`columns` maps []"),
        ("params: {floor: 0}", "params: {flor: 0}",
         "There is no parameter of `retail-ecommerce/amount_not_negative` `flor`."),
        ("columns: {amount: net_revenue}", "columns: {amount: 3}",
         "`amount` maps to 3, not to a column name."),
    ],
)  # fmt: skip
def test_a_broken_pack_rule_is_a_reference_finding(
    project: Path, edit: Edit, old: str, new: str, message: str
) -> None:
    add_rule(project, edit, VALID.replace(old, new))
    found = at(project, MART)
    assert any(rule == "V2/reference" and message in text for rule, text in found), found


def test_a_rule_without_a_check_is_reported(project: Path, edit: Edit) -> None:
    rule = "      - {id: mart_rev_custom, type: custom, engine: harness, implementation: x}\n"
    add_rule(project, edit, rule)
    found = at(project, MART)
    assert ("V2/reference", "A `custom` rule of engine `harness` names no pack check.") in found


def test_a_column_of_another_contract_is_reported(project: Path, edit: Edit) -> None:
    """`gross_amount` is a column of the input contract, not of the mart."""
    add_rule(project, edit, VALID.replace("{amount: net_revenue}", "{amount: gross_amount}"))
    found = at(project, MART)
    assert ("V2/reference", "There is no column of this object `gross_amount`.") in found


def test_rules_of_other_engines_are_not_checked(project: Path, edit: Edit) -> None:
    rule = (
        "      - {id: mart_rev_soda, type: custom, engine: soda, "
        "implementation: {check: nowhere/nothing}}\n"
    )
    add_rule(project, edit, rule)
    assert at(project, MART) == []
