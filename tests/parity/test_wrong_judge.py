"""How the wrong-transform runner judges a verify run, and how V9 writes totals (no verify run).

`check_wrong` copies the project, applies `replaces` and judges the first failing step of the
evidence. Here `run_verify` is replaced by a fake that returns a given evidence document, so the
judgement is tested on its own (Q-085: a V7 catch is a `V7/quality` error that says the named
rule *fails*; a rule that cannot run is no catch).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from harness.core.parity import wrong
from harness.core.parity.wrong import check_wrong, load_wrong
from harness.core.verify.parity import _number
from harness.errors import ConfigError

SQL = "transforms/staging/sales/stg_salesdb__sales_order.sql"
REPLACEMENT = "select 1 as order_id from sales_order"
ORDER = ("V1", "V2", "V3", "V4", "V5", "V5b", "V6", "V7", "V8", "V9")
FAILS = "Quality rule `mart_rev_region_valid` of mart.retail.monthly_net_revenue#region fails: "
FAILS += "measured 12, expected mustBe 0."
CANNOT = "Quality rule `mart_rev_region_valid` of mart.retail.monthly_net_revenue#region cannot "
CANNOT += "run: the column does not exist."


def evidence(failed: str | None, *findings: tuple[str, str]) -> dict[str, Any]:
    """Every step passes up to `failed`, which carries the given (rule, message) errors."""
    return failing({} if failed is None else {failed: findings})


def failing(failed: Mapping[str, Sequence[tuple[str, str]]]) -> dict[str, Any]:
    """Every step passes but the given ones, which carry their (rule, message) errors."""
    steps = []
    for step in ORDER:
        status = "fail" if step in failed else "pass"
        found = [
            {"rule": rule, "severity": "error", "message": message, "hint": "h", "location": ""}
            for rule, message in failed.get(step, ())
        ]
        steps.append({"id": step, "status": status, "findings": found})
    return {"status": "fail" if failed else "pass", "steps": steps}


def golden(tmp_path: Path, expect: str) -> Path:
    path = tmp_path / "goldens" / "RET-001" / "case.yaml"
    path.parent.mkdir(parents=True)
    replaced = {"migration": "RET-001", "description": "Synthetic.", "covers": []}
    lines = [f"{key}: {value}" for key, value in replaced.items()]
    lines += ["replaces:", f"  {SQL}: |", "    " + REPLACEMENT, f"expect: {expect}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


@pytest.fixture
def judge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., Any]:
    root = tmp_path / "project"
    (root / SQL).parent.mkdir(parents=True)
    (root / SQL).write_text("select 2 as order_id from sales_order\n", encoding="utf-8")

    def run(expect: str, document: dict[str, Any]) -> Any:
        seen: list[Path] = []

        def fake(workdir: Path, migration: str, **_: Any) -> SimpleNamespace:
            seen.append(workdir)
            assert migration == "RET-001"
            assert (workdir / SQL).read_text(encoding="utf-8").startswith("select 1")
            return SimpleNamespace(evidence=document, path="evidence/summary.json")

        monkeypatch.setattr(wrong, "run_verify", fake)
        index = len(list(tmp_path.glob("work*")))
        workdir = tmp_path / f"work{index}"
        path = golden(tmp_path / f"golden{index}", expect)
        outcome = check_wrong(root, load_wrong(path), workdir=workdir, environ={})
        assert seen == [workdir]
        assert (root / SQL).read_text(encoding="utf-8").startswith("select 2"), "root untouched"
        return outcome

    return run


V7 = "{step: V7, rule: mart_rev_region_valid}"


def test_a_failing_quality_rule_is_a_v7_catch(judge: Callable[..., Any]) -> None:
    outcome = judge(V7, evidence("V7", ("V7/quality", FAILS)))
    assert (outcome.first_failed_step, outcome.as_expected) == ("V7", True)
    assert outcome.rules == ("V7/quality",)
    assert outcome.messages == (FAILS,)


@pytest.mark.parametrize(
    "found",
    [
        ("V7/quality", CANNOT),  # the rule cannot run
        ("V7/check", FAILS),  # another rule family
        ("V7/quality", FAILS.replace("mart_rev_region_valid", "mart_rev_rows")),  # another id
        ("V7/quality", f"Before: {FAILS}"),  # not the start of the message
    ],
    ids=["cannot-run", "other-rule-family", "other-id", "not-at-start"],
)
def test_other_v7_failures_are_no_catch(judge: Callable[..., Any], found: tuple[str, str]) -> None:
    outcome = judge(V7, evidence("V7", found))
    assert (outcome.first_failed_step, outcome.as_expected) == ("V7", False)


def test_a_failure_at_another_step_is_no_catch(judge: Callable[..., Any]) -> None:
    outcome = judge(V7, evidence("V6", ("V6/schema", "Column `region` is missing.")))
    assert (outcome.first_failed_step, outcome.as_expected) == ("V6", False)


def test_a_run_without_failure_is_no_catch(judge: Callable[..., Any]) -> None:
    outcome = judge(V7, evidence(None))
    assert (outcome.first_failed_step, outcome.as_expected) == (None, False)
    assert outcome.rules == ()


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        (("V9/filters",), True),
        (("V9/filters", "V9/total"), True),
        (("V9/rounding",), False),
    ],
)
def test_a_v9_catch_needs_the_hint_category(
    judge: Callable[..., Any], rules: tuple[str, ...], expected: bool
) -> None:
    document = evidence("V9", *[(rule, "Case `feb_boundary` differs.") for rule in rules])
    outcome = judge("{step: V9, hint: filters}", document)
    assert (outcome.first_failed_step, outcome.as_expected) == ("V9", expected)


# --- a mistake in a pack metric: V8 fails before V9 ---------------------------------------------

FIRST = "{step: V9, hint: units_currency, first: V8}"
METRIC = ("V8/fixture", "net_revenue on the fixture `basic`: the mart gives 165000, not 150000.")
BROKEN = ("V8/metric", "net_revenue cannot run.")
UNITS = ("V9/units_currency", "Case `feb_boundary` differs by 1.1.")
ROUNDING = ("V9/rounding", "Case `feb_boundary` differs by 1.")


def test_first_and_the_hint_of_the_step_are_a_catch(judge: Callable[..., Any]) -> None:
    outcome = judge(FIRST, failing({"V8": [METRIC], "V9": [UNITS]}))
    assert (outcome.first_failed_step, outcome.as_expected) == ("V8", True)
    assert UNITS[0] in outcome.rules, "the outcome shows what the step said"


@pytest.mark.parametrize(
    ("failed", "first"),
    [
        ({"V8": [METRIC]}, "V8"),  # V9 passes: parity never saw the mistake
        ({"V8": [METRIC], "V9": [ROUNDING]}, "V8"),  # V9 fails for another reason
        ({"V8": [METRIC], "V9": []}, "V8"),
        ({"V8": [METRIC, UNITS], "V9": [ROUNDING]}, "V8"),  # the hint stands at the wrong step
        ({"V8": [BROKEN], "V9": [UNITS]}, "V8"),  # V8 could not run, so it caught nothing
        ({"V9": [UNITS]}, "V9"),  # V8 passes, so the metric does not catch it
        ({"V7": [("V7/quality", FAILS)], "V8": [METRIC], "V9": [UNITS]}, "V7"),  # fails earlier
        ({}, None),
    ],
    ids=[
        "step-passes",
        "other-hint",
        "no-hint",
        "hint-at-first",
        "first-did-not-run",
        "first-passes",
        "earlier-step",
        "nothing-fails",
    ],
)
def test_first_never_loosens_what_the_step_must_say(
    judge: Callable[..., Any], failed: dict[str, Any], first: str | None
) -> None:
    outcome = judge(FIRST, failing(failed))
    assert (outcome.first_failed_step, outcome.as_expected) == (first, False)


def test_without_first_an_earlier_failure_is_no_catch(judge: Callable[..., Any]) -> None:
    outcome = judge("{step: V9, hint: units_currency}", failing({"V8": [METRIC], "V9": [UNITS]}))
    assert (outcome.first_failed_step, outcome.as_expected) == ("V8", False)


@pytest.mark.parametrize(("rule", "expected"), [(FAILS, True), (CANNOT, False)])
def test_first_works_with_a_quality_rule_too(
    judge: Callable[..., Any], rule: str, expected: bool
) -> None:
    document = failing({"V6": [("V6/schema", "Missing.")], "V7": [("V7/quality", rule)]})
    outcome = judge("{step: V7, rule: mart_rev_region_valid, first: V6}", document)
    assert (outcome.first_failed_step, outcome.as_expected) == ("V6", expected)


@pytest.mark.parametrize("first", ["V9", "V13", "V10", "V42", "metrics", "[V8]", "8"])
def test_first_must_be_a_verify_step_before_the_step(tmp_path: Path, first: str) -> None:
    path = golden(tmp_path, f"{{step: V9, hint: filters, first: {first}}}")
    with pytest.raises(ConfigError):
        load_wrong(path)


def test_v5b_comes_before_v6(tmp_path: Path) -> None:
    """The order of the steps, not of their names."""
    path = golden(tmp_path, "{step: V6, rule: x, first: V5b}")
    assert load_wrong(path).expect.first == "V5b"
    with pytest.raises(ConfigError):
        load_wrong(golden(tmp_path / "late", "{step: V5b, rule: x, first: V6}"))


def test_the_workdir_must_be_empty(tmp_path: Path) -> None:
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "left_over.txt").write_text("x", encoding="utf-8")
    path = golden(tmp_path, V7)
    with pytest.raises(ConfigError):
        check_wrong(tmp_path, load_wrong(path), workdir=workdir, environ={})


# --- totals written into summary.json -----------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (Decimal("934500000.000000"), 934500000),
        (Decimal(2**53 + 1), 2**53 + 1),  # exact above the float range of integers
        (Decimal("2E+3"), 2000),
        (Decimal("1.5"), 1.5),
        (340, 340),
    ],
)
def test_totals_are_exact_ints_when_whole_and_floats_otherwise(value: Any, expected: Any) -> None:
    found = _number(value)
    assert found == expected
    assert type(found) is type(expected)
