"""`id_prefix` of a pack (SPEC 15.1, D-053): its pattern, and PCK-001 on missing and shared ones.

The synthetic pack `sample` of `packs_support` has no evals and no prefix, so it passes. Each test
adds or breaks one thing. The example project's packs declare RET, TEL and MKT. A schema failure of
a pack is reported under PCK-001 ("pack valid", SPEC 14), not V2/schema, as for every pack field.
A prefix may not be a family of rule ids (CON-001 would read as a rule), evals use the prefix, and
a migration id uses the prefix of its pack (V2/reference at `id`).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from harness.interfaces import Finding
from packs_support import (
    PACK,
    add_sample,
    expect,
    lint_findings,
    located,
    pack_yaml,
    replace_once,
    write,
)

ROOT = Path(__file__).resolve().parents[2]

INDUSTRY = "industry: cross_industry\n"


@pytest.fixture
def root(project: Path) -> Path:
    add_sample(project)
    return project


def line_of(root: Path, file: str, start: str) -> int:
    """The line number of the only line of a file that starts with a text."""
    lines = (root / file).read_text("utf-8").splitlines()
    found = [number for number, line in enumerate(lines, 1) if line.startswith(start)]
    assert len(found) == 1, f"{start!r} starts {len(found)} lines of {file}"
    return found[0]


def set_prefix(root: Path, value: str) -> None:
    replace_once(root, PACK, INDUSTRY, f"{INDUSTRY}id_prefix: {value}\n")


def add_evals(root: Path, evals: str = "[SMP-001]") -> None:
    text = (root / PACK).read_text("utf-8")
    assert "  evals:" not in text
    write(root, PACK, f"{text}  evals: {evals}\n")


# --- the pattern ------------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["ret", "R", "RETAIL", "Ret", "R3T", '"RE-T"', '""'])
def test_id_prefix_with_a_wrong_pattern_is_a_schema_error(root: Path, value: str) -> None:
    set_prefix(root, value)
    found = expect(root, PACK, "PCK-001", "id_prefix", "^[A-Z]{2,5}$")
    assert [f.location for f in found] == [f"{PACK}:{line_of(root, PACK, 'id_prefix:')}"]


@pytest.mark.parametrize("value", ["SM", "SMP", "SAMPL"])
def test_id_prefix_of_two_to_five_capitals_passes(root: Path, value: str) -> None:
    set_prefix(root, value)
    add_evals(root, f"[{value}-001]")
    assert lint_findings(root) == []


# --- PCK-001: evals need a prefix -------------------------------------------------------------


def test_pack_with_evals_and_no_id_prefix_is_reported_at_provides_evals(root: Path) -> None:
    add_evals(root)
    found = expect(root, PACK, "PCK-001", "id_prefix")
    assert [f.location for f in found] == [f"{PACK}:{line_of(root, PACK, '  evals:')}"]


def test_pack_with_evals_and_an_id_prefix_passes(root: Path) -> None:
    set_prefix(root, "SMP")
    add_evals(root)
    assert lint_findings(root) == []


def test_empty_evals_need_no_id_prefix(root: Path) -> None:
    add_evals(root, "[]")
    assert lint_findings(root) == []


def test_skeleton_pack_without_evals_or_prefix_passes(project: Path) -> None:
    text = pack_yaml("blank", status="skeleton")
    assert "id_prefix" not in text and "evals" not in text
    write(project, "packs/blank/pack.yaml", text)
    assert lint_findings(project, "packs/blank/") == []


# --- PCK-001: a prefix belongs to one pack ----------------------------------------------------


def test_prefix_of_another_pack_is_reported_at_id_prefix_naming_that_pack(root: Path) -> None:
    set_prefix(root, "RET")  # declared by retail-ecommerce in the example project
    found = expect(root, PACK, "PCK-001", "RET", "retail-ecommerce")
    assert [f.location for f in found] == [f"{PACK}:{line_of(root, PACK, 'id_prefix:')}"]


def test_both_packs_that_share_a_prefix_are_reported(root: Path) -> None:
    set_prefix(root, "TEL")
    other = "packs/telco/pack.yaml"
    telco = [
        f
        for f in lint_findings(root, other)
        if f.rule == "PCK-001" and "sample" in f"{f.message}\n{f.hint}"
    ]
    assert [f.location for f in telco] == [f"{other}:{line_of(root, other, 'id_prefix:')}"]
    expect(root, PACK, "PCK-001", "TEL", "telco")


def test_prefix_used_by_two_other_packs_names_both_sorted(root: Path) -> None:
    set_prefix(root, "MKT")
    replace_once(root, "packs/telco/pack.yaml", "id_prefix: TEL\n", "id_prefix: MKT\n")
    (finding,) = expect(root, PACK, "PCK-001", "MKT")
    assert "marketing, telco" in finding.message


def test_an_own_prefix_is_no_duplicate(root: Path) -> None:
    """The pack is not compared with itself: a unique prefix gives no finding."""
    set_prefix(root, "SMP")
    assert lint_findings(root) == []
    assert lint_findings(root, "packs/") == []


# --- PCK-001: a prefix is no family of rule ids -----------------------------------------------


def rule_families() -> list[str]:
    """The families of the rule ids of SPEC 14, read from the SPEC, not from the code."""
    spec = (ROOT / "docs" / "SPEC.md").read_text("utf-8")
    start = spec.index("\n## 14.")
    section = spec[start : spec.index("\n## 15.", start)]
    return sorted({match[:3] for match in re.findall(r"\b[A-Z]{3}-\d{3}\b", section)})


@pytest.mark.parametrize("value", ["CON", "PCK", "SGN"])
def test_prefix_that_is_a_family_of_rule_ids_is_reported_at_id_prefix(
    root: Path, value: str
) -> None:
    set_prefix(root, value)
    found = expect(root, PACK, "PCK-001", value, "rule")
    assert [f.location for f in found] == [f"{PACK}:{line_of(root, PACK, 'id_prefix:')}"]
    assert f"{value}-001" in found[0].message


def test_every_rule_family_of_spec_14_is_refused(root: Path) -> None:
    families = rule_families()
    assert {"CON", "PCK", "SGN", "TRF"} <= set(families), families
    refused = set()
    for value in families:
        replace_once(root, PACK, INDUSTRY, f"{INDUSTRY}id_prefix: {value}\n")
        if located(lint_findings(root), PACK, "PCK-001", value, "rule"):
            refused.add(value)
        replace_once(root, PACK, f"{INDUSTRY}id_prefix: {value}\n", INDUSTRY)
    assert sorted(set(families) - refused) == []


@pytest.mark.parametrize("value", ["CST", "CO", "CONS", "PCKX"])
def test_prefix_that_only_resembles_a_rule_family_passes(root: Path, value: str) -> None:
    set_prefix(root, value)
    assert lint_findings(root) == []


# --- PCK-001: evals use the prefix ------------------------------------------------------------


def test_each_eval_without_the_prefix_is_reported_at_its_entry(root: Path) -> None:
    set_prefix(root, "SMP")
    evals = ["SMP-001", "RET-002", "SMP002", "SMPX-003", "SMP-004"]
    add_evals(root, "\n" + "".join(f"    - {name}\n" for name in evals).rstrip("\n"))
    findings = [f for f in lint_findings(root) if f.rule == "PCK-001" and "`SMP-`" in f.message]
    wrong = ["RET-002", "SMP002", "SMPX-003"]
    expected = [f"{PACK}:{line_of(root, PACK, f'    - {name}')}" for name in wrong]
    assert sorted(f.location for f in findings) == sorted(expected)
    for name, location in zip(wrong, expected, strict=True):
        (finding,) = [f for f in findings if f.location == location]
        assert f"`{name}`" in finding.message and finding.severity == "error"


# --- V2/reference: a migration id uses the prefix of its pack ---------------------------------

FOLDER = "migrations/RET-001-monthly-net-revenue"
MANIFEST = f"{FOLDER}/migration.yaml"


def prefix_findings(project: Path) -> list[Finding]:
    """The V2/reference findings of the example manifest that are about its pack's prefix."""
    return [
        f
        for f in lint_findings(project, MANIFEST)
        if f.rule == "V2/reference" and "start with" in f.message
    ]


def test_example_migration_uses_the_prefix_of_its_pack(project: Path) -> None:
    assert prefix_findings(project) == []


def test_migration_id_without_its_packs_prefix_is_reported_at_id(project: Path) -> None:
    replace_once(project, MANIFEST, "pack: retail-ecommerce\n", "pack: telco\n")
    found = prefix_findings(project)
    assert [f.location for f in found] == [f"{MANIFEST}:{line_of(project, MANIFEST, 'id:')}"]
    (finding,) = found
    assert finding.severity == "error"
    assert all(text in finding.message for text in ("RET-001", "telco", "TEL-"))


def test_migration_of_a_pack_without_a_prefix_is_reported_at_pack(project: Path) -> None:
    text = (project / "packs/core/pack.yaml").read_text("utf-8")
    assert "id_prefix" not in text
    replace_once(project, MANIFEST, "pack: retail-ecommerce\n", "pack: core\n")
    # D-053: a pack with migrations declares `id_prefix`; nothing to compare the id with.
    assert prefix_findings(project) == []
    found = [
        f
        for f in lint_findings(project, MANIFEST)
        if f.rule == "V2/reference" and "no `id_prefix`" in f.message
    ]
    line = 1 + (project / MANIFEST).read_text("utf-8").splitlines().index("pack: core")
    assert [f.location for f in found] == [f"{MANIFEST}:{line}"]
    assert "core" in found[0].message


def test_prefix_that_a_project_rule_family_uses_is_refused(project: Path) -> None:
    write(
        project,
        "standards/rules/acme.yaml",
        "version: 1.0.0\nrules:\n  - id: ACM-001\n    title: Example\n    severity: warning\n"
        "    applies_to: [metric]\n    layer: org\n    message: Example.\n"
        "    fix_hint: Example.\n    rationale: Example.\n",
    )
    replace_once(project, "packs/telco/pack.yaml", "id_prefix: TEL\n", "id_prefix: ACM\n")
    found = [
        f
        for f in lint_findings(project, "packs/telco/pack.yaml")
        if f.rule == "PCK-001" and "rule" in f.message
    ]
    assert len(found) == 1
    assert "ACM-001" in found[0].message
