"""PCK-001 in `harness lint` (SPEC 14): a pack is valid, complete and says what it provides.

The synthetic pack `sample` passes; each test breaks one thing and expects its finding at the
file the interface names. Formats of glossary, checks and parity profiles are harness-owned.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from packs_support import (
    CHECK,
    CHECK_TEXT,
    GLOSSARY,
    PACK,
    PROFILE,
    REFERENCE,
    SAMPLE,
    add_sample,
    expect,
    lint_findings,
    located,
    replace_once,
    write,
)


@pytest.fixture
def root(project: Path) -> Path:
    add_sample(project)
    return project


def provide(root: Path, line: str) -> None:
    """Replace one line of the `provides` block, such as `  checks: [a, b]`."""
    key = line.strip().partition(":")[0]
    text = (root / PACK).read_text("utf-8")
    old = next(item for item in text.splitlines() if item.startswith(f"  {key}:"))
    replace_once(root, PACK, f"{old}\n", f"{line}\n")


def test_sample_pack_has_no_finding(root: Path) -> None:
    """The positive control: every negative test below breaks exactly one thing."""
    assert lint_findings(root) == []


def test_new_kinds_are_checked_not_skipped(root: Path) -> None:
    from harness.core.lint import lint

    report = lint(root)
    for path in (GLOSSARY, CHECK, PROFILE):
        assert path in report.checked
        assert path not in report.not_checked
    assert REFERENCE in report.checked  # reference contracts are ODCS since semantic-layer
    assert REFERENCE not in report.not_checked


# --- provides: both directions, one finding per name ----------------------------------------------

MISSING = [
    ("  metrics: [widget_total, ghost_metric]", "ghost_metric"),
    ("  checks: [non_negative_amount, ghost_check]", "ghost_check"),
    ("  parity_profiles: [strict_amounts, ghost_profile]", "ghost_profile"),
    ("  reference_contracts: [widgets, ghost_entity]", "ghost_entity"),
]


@pytest.mark.parametrize(("line", "name"), MISSING)
def test_provided_name_without_its_file_is_reported(root: Path, line: str, name: str) -> None:
    provide(root, line)
    expect(root, PACK, "PCK-001", name)


UNLISTED = [
    ("metrics", f"{SAMPLE}/metrics/extra_metric.yaml", "extra_metric"),
    ("checks", f"{SAMPLE}/checks/extra_check.yaml", "extra_check"),
    ("parity_profiles", f"{SAMPLE}/parity-profiles/extra_profile.yaml", "extra_profile"),
    ("reference_contracts", f"{SAMPLE}/reference-contracts/gadgets.odcs.yaml", "gadgets"),
]


@pytest.mark.parametrize(("what", "path", "name"), UNLISTED)
def test_file_not_listed_in_provides_is_reported(
    root: Path, what: str, path: str, name: str
) -> None:
    source, old = {
        "metrics": (f"{SAMPLE}/metrics/widget_total.yaml", "id: widget_total"),
        "checks": (CHECK, "id: non_negative_amount"),
        "parity_profiles": (PROFILE, "name: strict_amounts"),
        "reference_contracts": (REFERENCE, "name: widgets"),
    }[what]
    text = (root / source).read_text("utf-8")
    assert text.count(old) == 1
    write(root, path, text.replace(old, old.split(": ")[0] + f": {name}"))
    expect(root, PACK, "PCK-001", name)


def test_one_finding_per_missing_name(root: Path) -> None:
    provide(root, "  checks: [non_negative_amount, ghost_one, ghost_two]")
    findings = located(lint_findings(root), PACK, "PCK-001")
    assert len(located(findings, PACK, "PCK-001", "ghost_one")) == 1
    assert len(located(findings, PACK, "PCK-001", "ghost_two")) == 1
    assert not located(findings, PACK, "PCK-001", "non_negative_amount")


def test_name_listed_in_the_wrong_list_is_reported_both_ways(root: Path) -> None:
    provide(root, "  checks: [strict_amounts]")
    provide(root, "  parity_profiles: [non_negative_amount]")
    for name in ("strict_amounts", "non_negative_amount"):
        assert len(located(lint_findings(root), PACK, "PCK-001", name)) >= 1


# --- glossary -----------------------------------------------------------------------------


@pytest.mark.parametrize("count", [0, 1, 3, 30])
def test_glossary_terms_must_equal_the_number_of_terms(root: Path, count: int) -> None:
    provide(root, f"  glossary_terms: {count}")
    expect(root, PACK, "PCK-001", "glossary_terms")


def test_glossary_terms_without_a_glossary_file_is_reported(root: Path) -> None:
    (root / GLOSSARY).unlink()
    expect(root, PACK, "PCK-001", "glossary_terms")


def test_no_glossary_and_zero_terms_passes(root: Path) -> None:
    (root / GLOSSARY).unlink()
    provide(root, "  glossary_terms: 0")
    assert lint_findings(root) == []


def test_duplicate_glossary_id_is_reported_at_the_glossary(root: Path) -> None:
    replace_once(root, GLOSSARY, "  - id: widget_amount\n", "  - id: widget\n")
    replace_once(root, GLOSSARY, "    related: [widget]\n", "")
    expect(root, GLOSSARY, "PCK-001", "widget")


def test_related_to_an_unknown_term_is_reported_at_the_glossary(root: Path) -> None:
    replace_once(root, GLOSSARY, "related: [widget]", "related: [widget, sprocket]")
    expect(root, GLOSSARY, "PCK-001", "sprocket")


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        ("    term_vi: Tiện ích\n", "", "term_vi"),
        ("  - id: widget\n", "  - id: Widget Thing\n", "Widget Thing"),
        ("    synonyms_en: [gadget]\n", "    synonyms_en: gadget\n", "synonyms_en"),
        ("    definition_en: A synthetic", "    colour: blue\n    definition_en: A synthetic",
         "colour"),
    ],
)  # fmt: skip
def test_glossary_schema_errors(root: Path, old: str, new: str, text: str) -> None:
    replace_once(root, GLOSSARY, old, new)
    expect(root, GLOSSARY, "V2/schema", text)


# --- checks -------------------------------------------------------------------------------


def set_check(root: Path, old: str, new: str) -> None:
    replace_once(root, CHECK, old, new)


def test_check_id_must_equal_the_file_name(root: Path) -> None:
    set_check(root, "id: non_negative_amount", "id: positive_amount")
    expect(root, CHECK, "PCK-001", "positive_amount")


@pytest.mark.parametrize(
    ("sql", "text"),
    [
        ("select md5(amount) as h from checked where amount < :floor", "md5"),
        ("select amount from checked where amount < ${floor}", "templating"),
        ("select amount from checked where amount < {{ floor }}", "templating"),
        ("select amount from other_rows where amount < :floor", "other_rows"),
        ("select amount from checked where amount < :ceiling", "ceiling"),
        ("select amount from checked where amount < now()", "now"),
        ("select amount from checked where amount <", ""),
    ],
)
def test_check_sql_is_canonical(root: Path, sql: str, text: str) -> None:
    set_check(root, "  select amount from checked where amount < :floor\n", f"  {sql}\n")
    found = expect(root, CHECK, "PCK-001", text)
    assert not located(lint_findings(root), CHECK, "NEU-002"), "findings are PCK-001, not NEU-002"
    assert found


def test_check_sql_may_use_its_declared_aliases_and_parameters(root: Path) -> None:
    set_check(
        root,
        "  select amount from checked where amount < :floor\n",
        "  with low as (select c.amount from checked as c where c.amount < :floor)\n"
        "  select round(amount, 0) as amount from low\n",
    )
    assert lint_findings(root) == []


def test_examples_need_a_failing_case(root: Path) -> None:
    set_check(root, "    violations: 1\n", "    violations: 0\n")
    expect(root, CHECK, "PCK-001")


def test_examples_need_a_passing_case(root: Path) -> None:
    set_check(root, "    violations: 0\n", "    violations: 2\n")
    expect(root, CHECK, "PCK-001")


def test_example_inputs_use_only_declared_aliases(root: Path) -> None:
    set_check(root, "inputs: {checked: [{amount: -1}", "inputs: {unchecked: [{amount: -1}")
    expect(root, CHECK, "PCK-001", "unchecked")


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        ("severity: error", "severity: fatal", "fatal"),
        ("title_vi: Giá trị không âm\n", "", "title_vi"),
        ("floor: {type: number, default: 0}", "floor: {type: money, default: 0}", "money"),
        ("    violations: 1\n", "    violations: -1\n", "violations"),
        ("    violations: 1\n", "    violations: many\n", "violations"),
        ("severity: error\n", "severity: error\nowner: nobody\n", "owner"),
    ],
)
def test_check_schema_errors(root: Path, old: str, new: str, text: str) -> None:
    set_check(root, old, new)
    expect(root, CHECK, "V2/schema", text)


def test_check_without_sql_is_a_schema_error(root: Path) -> None:
    text = CHECK_TEXT.replace("sql: |\n  select amount from checked where amount < :floor\n", "")
    write(root, CHECK, text)
    expect(root, CHECK, "V2/schema", "sql")


# --- parity profiles ----------------------------------------------------------------------


def test_profile_name_must_equal_the_file_name(root: Path) -> None:
    replace_once(root, PROFILE, "name: strict_amounts", "name: loose_amounts")
    expect(root, PROFILE, "PCK-001", "loose_amounts")


@pytest.mark.parametrize(
    "measures",
    ["{abs_tolerance: 1, rel_tolerance: 0}", "{abs_tolerance: 0, rel_tolerance: 0.001}"],
)
def test_tolerance_above_zero_needs_a_reason(root: Path, measures: str) -> None:
    """A schema rule of the profile model (as PAR-001), so V2/schema at the `measures` line."""
    replace_once(root, PROFILE, "{abs_tolerance: 0, rel_tolerance: 0}", measures)
    found = expect(root, PROFILE, "V2/schema", "reason")
    assert [f.location for f in found] == [f"{PROFILE}:5"]
    assert all("reason" in f.message for f in found)


def test_tolerance_with_a_reason_passes(root: Path) -> None:
    replace_once(
        root,
        PROFILE,
        "{abs_tolerance: 0, rel_tolerance: 0}",
        '{abs_tolerance: 1, rel_tolerance: 0, reason: "Legacy rounds each line to 1 VND."}',
    )
    assert lint_findings(root) == []


@pytest.mark.parametrize(
    ("old", "new", "text"),
    [
        ("max_key_mismatch: 0", "max_key_mismatch: -1", "max_key_mismatch"),
        ("fail_on_total: true", "fail_on_total: perhaps", "fail_on_total"),
        ("{abs_tolerance: 0,", "{abs_tolerance: -1,", "abs_tolerance"),
        ("trim_strings: true", "trim_strings: yes please", "trim_strings"),
        ("description_vi: Giá trị phải khớp đến từng đơn vị.\n", "", "description_vi"),
        ("fail_on_total: true\n", "fail_on_total: true\nstrictness: high\n", "strictness"),
    ],
)
def test_profile_schema_errors(root: Path, old: str, new: str, text: str) -> None:
    replace_once(root, PROFILE, old, new)
    expect(root, PROFILE, "V2/schema", text)
