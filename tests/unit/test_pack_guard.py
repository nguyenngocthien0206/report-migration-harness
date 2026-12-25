"""PCK-003 in `harness guard` (SPEC 14): a formula change of a metric needs a major version bump.

The label `oracle-change-approved` does not lower it: a changed formula is a new metric version,
whoever approves it. Names, descriptions, synonyms and monitoring change freely.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from git_repo import METRIC, Bases, GitRepo, isolate
from harness.core.guard import GuardReport, check_changes
from harness.interfaces import Finding

type RepoAt = Callable[[str], GitRepo]

LABEL = "oracle-change-approved"
ORDERS = "packs/retail-ecommerce/metrics/orders_count.yaml"


@pytest.fixture(scope="module")
def bases(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Bases:
    return Bases(examples, tmp_path_factory.mktemp("bases"))


@pytest.fixture
def repo(bases: Bases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    isolate(monkeypatch)
    return bases.copy("approved", tmp_path / "repo")


def pck003(report: GuardReport) -> list[Finding]:
    return [f for f in report.findings if f.rule == "PCK-003"]


def guard(repo: GitRepo, *labels: str) -> GuardReport:
    return check_changes(repo.root, "main", labels)


# Formula fields of `net_revenue`, one change each: (old, new).
FORMULA = {
    "measure.expr": ('"gross_amount_incl_tax / (1 + tax_rate)"', '"gross_amount_incl_tax / 1.1"'),
    "measure.agg": ("agg: sum", "agg: max"),
    "filters removed": ('  - "not is_deleted"\n', ""),
    "filters added": ('  - "not is_deleted"\n', '  - "not is_deleted"\n  - "region <> \'HN\'"\n'),
    "rounding": ("rounding: {decimals: 0,", "rounding: {decimals: 2,"),
    "time_dimension": ("time_dimension: order_date", "time_dimension: delivered_date"),
    "grain": ("grain: day", "grain: month"),
    "entity": ("entity: orders ", "entity: order_lines "),
    "type": ("type: simple ", "type: cumulative "),
    "window": ("grain: day", "window: 7d\ngrain: day"),
}


# `parameters` feed the SQL and `unit` says how the number reads: formula fields too.
PARAMETER = "  include_pending: {type: boolean, default: true}\n"
PARAMETERS_AND_UNIT = {
    "parameter default changed": (PARAMETER, PARAMETER.replace("true", "false")),
    "parameter added": (PARAMETER, PARAMETER + '  region_code: {type: string, default: "HN"}\n'),
    "unit": ("unit: currency", "unit: thousand_vnd"),
}


@pytest.mark.parametrize("field", PARAMETERS_AND_UNIT)
def test_parameter_or_unit_change_without_major_bump_fails(repo: GitRepo, field: str) -> None:
    repo.edit(METRIC, *PARAMETERS_AND_UNIT[field])
    report = guard(repo)
    found = pck003(report)
    assert [f.location.partition(":")[0] for f in found] == [METRIC]
    assert all(f.severity == "error" for f in found)
    name = "unit" if field == "unit" else "parameters"
    assert f"`{name}`" in found[0].message
    assert not report.passed


@pytest.mark.parametrize("field", PARAMETERS_AND_UNIT)
def test_parameter_or_unit_change_with_a_minor_bump_still_fails(repo: GitRepo, field: str) -> None:
    repo.edit(METRIC, *PARAMETERS_AND_UNIT[field])
    repo.edit(METRIC, "version: 1.0.0", "version: 1.1.0")
    assert [f.location.partition(":")[0] for f in pck003(guard(repo))] == [METRIC]


@pytest.mark.parametrize("field", PARAMETERS_AND_UNIT)
def test_parameter_or_unit_change_with_major_bump_passes(repo: GitRepo, field: str) -> None:
    repo.edit(METRIC, *PARAMETERS_AND_UNIT[field])
    repo.edit(METRIC, "version: 1.0.0", "version: 2.0.0")
    assert pck003(guard(repo)) == []


@pytest.mark.parametrize("field", FORMULA)
def test_formula_change_without_major_bump_fails(repo: GitRepo, field: str) -> None:
    repo.edit(METRIC, *FORMULA[field])
    report = guard(repo)
    found = pck003(report)
    assert [f.location.partition(":")[0] for f in found] == [METRIC]
    assert all(f.severity == "error" and f.message for f in found)
    assert not report.passed


def test_formula_change_fails_even_with_the_label(repo: GitRepo) -> None:
    repo.edit(METRIC, *FORMULA["measure.expr"])
    report = guard(repo, LABEL)
    assert report.approved
    found = pck003(report)
    assert found
    assert all(f.severity == "error" for f in found)
    assert not report.passed


@pytest.mark.parametrize("version", ["1.0.1", "1.1.0", "0.9.0", "1.0.0-rc.1"])
def test_bump_below_the_next_major_is_not_enough(repo: GitRepo, version: str) -> None:
    repo.edit(METRIC, *FORMULA["filters removed"])
    repo.edit(METRIC, "version: 1.0.0", f"version: {version}")
    assert [f.location.partition(":")[0] for f in pck003(guard(repo))] == [METRIC]


@pytest.mark.parametrize("version", ["2.0.0", "3.0.0", "2.1.0"])
def test_major_bump_allows_the_formula_change(repo: GitRepo, version: str) -> None:
    repo.edit(METRIC, *FORMULA["measure.expr"])
    repo.edit(METRIC, "version: 1.0.0", f"version: {version}")
    assert pck003(guard(repo)) == []


def test_committed_change_is_compared_with_the_base(repo: GitRepo) -> None:
    repo.edit(METRIC, *FORMULA["grain"])
    repo.commit()
    assert [f.location.partition(":")[0] for f in pck003(guard(repo))] == [METRIC]


def test_each_changed_metric_is_reported_once(repo: GitRepo) -> None:
    repo.edit(METRIC, *FORMULA["grain"])
    repo.edit(METRIC, *FORMULA["rounding"])
    repo.edit(ORDERS, "measure: {agg: count, expr: order_id}", "measure: {agg: count_distinct, "
              "expr: order_id}")  # fmt: skip
    found = sorted(f.location.partition(":")[0] for f in pck003(guard(repo)))
    assert found == sorted([METRIC, ORDERS])


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("description_en: Sum of order totals", "description_en: Total of order amounts"),
        ("name_vi: Doanh thu thuần", "name_vi: Doanh thu thuần (sau thuế)"),
        ("synonyms_en: [revenue, net sales, net revenue]", "synonyms_en: [revenue, net sales]"),
        ("kpi_drift_max_relative_change: 0.35", "kpi_drift_max_relative_change: 0.5"),
        ("owner_sme: retail-sme@example.com", "owner_sme: retail-lead@example.com"),
        ("  - Returns are not netted here.\n", "  - Returns are not netted here.\n  - More.\n"),
    ],
)
def test_other_fields_change_without_a_bump(repo: GitRepo, old: str, new: str) -> None:
    repo.edit(METRIC, old, new)
    assert pck003(guard(repo)) == []


def test_same_formula_written_differently_needs_no_bump(repo: GitRepo) -> None:
    repo.edit(METRIC, "rounding: {decimals: 0, apply: after_aggregation}",
              "rounding:\n  apply: after_aggregation\n  decimals: 0")  # fmt: skip
    repo.edit(METRIC, "grain: day", 'grain: "day"')
    repo.edit(METRIC, "type: simple ", "type: simple  # unchanged ")
    assert pck003(guard(repo)) == []


# --- currency (Q-051): naming it changes no number, changing it does ------------------------------

CURRENCY = "currency: {const: VND}"


def currency_line(repo: GitRepo) -> str:
    """The line of the base that names the currency of `net_revenue`."""
    lines = (repo.root / METRIC).read_text("utf-8").splitlines(keepends=True)
    (found,) = [line for line in lines if line.startswith("currency:")]
    return found


def test_naming_the_currency_for_the_first_time_needs_no_major_bump(repo: GitRepo) -> None:
    line = currency_line(repo)
    repo.edit(METRIC, line, "")
    repo.commit_to_base()
    repo.edit(METRIC, "unit: currency\n", f"unit: currency\n{line}")
    assert pck003(guard(repo)) == []


@pytest.mark.parametrize(
    "new",
    ["currency: {const: USD}\n", "currency: {column: currency_code}\n", ""],
    ids=["other code", "a column", "removed"],
)
def test_changing_or_removing_the_currency_needs_a_major_bump(repo: GitRepo, new: str) -> None:
    line = currency_line(repo)
    assert line.startswith(CURRENCY)
    repo.edit(METRIC, line, new)
    report = guard(repo)
    found = pck003(report)
    assert [f.location.partition(":")[0] for f in found] == [METRIC]
    assert "`currency`" in found[0].message
    assert not report.passed
    repo.edit(METRIC, "version: 1.0.0", "version: 2.0.0")
    assert pck003(guard(repo)) == []


# --- converting an amount changes what the metric returns -----------------------------------------

CONVERTED = (
    "currency: {const: VND, convert: "
    "{to: USD, entity: fx_rates, rate_type: FIRST_DAY, rate_date: month_start}}\n"
)
CONVERSIONS = {
    "another target": ("to: USD", "to: EUR"),
    "another rate table": ("entity: fx_rates", "entity: bank_rates"),
    "another rate type": ("rate_type: FIRST_DAY", "rate_type: CLOSING"),
    "another rate date": ("rate_date: month_start", "rate_date: day"),
}


def changed_currency(repo: GitRepo, old: str, new: str) -> None:
    """Only a new major version lets the currency line change from `old` to `new`."""
    repo.edit(METRIC, old, new)
    found = pck003(guard(repo))
    assert [f.location.partition(":")[0] for f in found] == [METRIC]
    assert "`currency`" in found[0].message
    repo.edit(METRIC, "version: 1.0.0", "version: 1.1.0")
    assert pck003(guard(repo)), "a minor version is not enough"
    repo.edit(METRIC, "version: 1.1.0", "version: 2.0.0")
    assert pck003(guard(repo)) == []


@pytest.mark.parametrize("change", CONVERSIONS)
def test_changing_a_conversion_needs_a_major_bump(repo: GitRepo, change: str) -> None:
    repo.edit(METRIC, currency_line(repo), CONVERTED)
    repo.commit_to_base()
    old, new = CONVERSIONS[change]
    changed_currency(repo, CONVERTED, CONVERTED.replace(old, new))


@pytest.mark.parametrize("added", [True, False], ids=["added", "removed"])
def test_adding_or_removing_a_conversion_needs_a_major_bump(repo: GitRepo, added: bool) -> None:
    plain = currency_line(repo)
    if added:
        changed_currency(repo, plain, CONVERTED)
    else:
        repo.edit(METRIC, plain, CONVERTED)
        repo.commit_to_base()
        changed_currency(repo, CONVERTED, plain)


def test_a_first_currency_that_converts_at_once_needs_a_major_bump(repo: GitRepo) -> None:
    """Naming the currency changes no number, but converting the amounts does."""
    line = currency_line(repo)
    repo.edit(METRIC, line, "")
    repo.commit_to_base()
    changed_currency(repo, "unit: currency\n", f"unit: currency\n{CONVERTED}")


def test_new_metric_needs_no_bump(repo: GitRepo) -> None:
    text = (repo.root / ORDERS).read_text("utf-8").replace("id: orders_count", "id: orders_total")
    repo.write("packs/retail-ecommerce/metrics/orders_total.yaml", text)
    assert pck003(guard(repo)) == []


def test_deleted_metric_needs_no_bump(repo: GitRepo) -> None:
    (repo.root / ORDERS).unlink()
    assert pck003(guard(repo)) == []


def test_no_change_has_no_finding(repo: GitRepo) -> None:
    assert pck003(guard(repo)) == []
