"""Layers and waivers of `harness standards check` (SPEC 14, SPEC 24 criterion 6).

Solved when: an expired waiver fails; layer attribution is shown; SPEC 24 criterion 6 passes
("Standards check passes; injected violations report correct IDs and layers; expired waivers fail").

Precedence is org > pack:<name> > core, whatever the order of the rule files. The winning entry is
the whole rule: its severity, params and applies_to.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from standards_support import (
    INPUT,
    LANDING,
    REFERENCE,
    TARGET,
    TODAY,
    WAIVERS,
    apply_patch,
    copy_examples,
    line_at,
    rename,
    rule_entry,
    show,
    write_rules,
)

PACK = "pack:retail-ecommerce"
WAIVER_HEADER = "# standards/waivers.yaml\nversion: 1.0.0\nwaivers:\n"
WVR_0001 = """\
  - id: WVR-0001
    rule: {rule}
    target: "{target}"
    reason: Landing keeps the source column name, so a timestamp ends in _date.
    approved_by: governance@example.com
    expires: "{expires}"
"""
WVR_0002 = """\
  - id: WVR-0002
    rule: PAR-001
    target: RET-001
    reason: Synthetic waiver that no finding needs.
    approved_by: governance@example.com
    expires: "2027-03-31"
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return copy_examples(tmp_path / "project")


def check(root: Path, today: date = TODAY, paths: tuple[Path, ...] = ()) -> Any:
    from harness.core.standards import check_standards

    return check_standards(root, paths, today=today)


def of(report: Any, rule: str) -> list[Any]:
    return [item for item in report.findings if item.finding.rule == rule]


def at(report: Any, rule: str, location: str) -> Any:
    found = [item for item in of(report, rule) if item.finding.location == location]
    assert len(found) == 1, f"one {rule} at {location} expected, got:\n{show(of(report, rule))}"
    return found[0]


def override(rule_id: str, layer: str, **changes: Any) -> dict[str, Any]:
    """Copy a core rule into a rule file entry of another layer."""
    from harness.core.standards.catalog import core_rules

    entry: dict[str, Any] = core_rules()[rule_id].model_dump(mode="json")
    entry.update(layer=layer, **changes)
    return entry


def write_waivers(root: Path, *entries: str) -> None:
    (root / WAIVERS).write_text(WAIVER_HEADER + "".join(entries), encoding="utf-8")


def waiver(
    expires: str, rule: str = "NAM-003", target: str = "land.sales.sales_order#order_date"
) -> str:
    return WVR_0001.format(rule=rule, target=target, expires=expires)


def waiver_findings(report: Any, severity: str) -> list[Any]:
    return [
        item
        for item in report.findings
        if item.finding.location.partition(":")[0] == WAIVERS
        and item.finding.severity == severity
        and item.waived_by is None
    ]


NAME_CNT = [rename(TARGET, "schema[0].properties[3].name", "order_cnt")]
# Landing contracts are no oracle, so removing their SLA adds no V2 finding.
NO_SLA = [{"file": LANDING, "remove": "slaProperties"}]


def order_cnt(root: Path) -> str:
    """Where NAME_CNT puts the violation."""
    return line_at(root, TARGET, "schema[0].properties[3]")


def order_date(root: Path) -> str:
    """The landing column that WVR-0001 waives for NAM-003."""
    return line_at(root, LANDING, "schema[0].properties[1]")


# --- Solved when: `uv run harness standards check tests/fixtures/examples` passes -----------------


def test_example_project_passes(root: Path) -> None:
    report = check(root)
    assert report.passed, show([f for f in report.findings if f.waived_by is None])
    unwaived_errors = [
        f for f in report.findings if f.finding.severity == "error" and f.waived_by is None
    ]
    assert unwaived_errors == []


def test_example_project_layers(root: Path) -> None:
    rules = check(root).rules
    for rule_id in ("NAM-001", "NAM-003", "PAR-001", "PAR-003"):
        assert rules[rule_id].layer == "org", rule_id
        assert rules[rule_id].rule.layer == "org"
        file = "naming" if rule_id.startswith("NAM") else "parity"
        assert rules[rule_id].source.replace("\\", "/").endswith(f"standards/rules/{file}.yaml")
    for rule_id in ("NAM-004", "CON-002", "GOV-003"):
        assert rules[rule_id].layer == "core", rule_id
    assert rules["CON-002"].source.replace("\\", "/").endswith("contracts.yaml")
    assert "standards/rules" not in rules["CON-002"].source.replace("\\", "/")


# --- SPEC 24 criterion 6: injected violations report correct ids and layers -----------------------


def test_core_violation_reports_layer_core(root: Path) -> None:
    apply_patch(root, NAME_CNT)
    found = at(check(root), "NAM-004", order_cnt(root))
    assert found.layer == "core"
    assert found.finding.severity == "warning"
    assert found.waived_by is None


def test_org_override_of_severity_wins(root: Path) -> None:
    file = write_rules(root, "abbreviations", [override("NAM-004", "org", severity="error")])
    apply_patch(root, NAME_CNT)
    report = check(root)
    found = at(report, "NAM-004", order_cnt(root))
    assert (found.layer, found.finding.severity) == ("org", "error")
    assert not report.passed
    assert report.rules["NAM-004"].layer == "org"
    assert report.rules["NAM-004"].source.replace("\\", "/").endswith(file)


def test_pack_override_reports_the_pack_layer(root: Path) -> None:
    write_rules(root, "retail_pack", [override("CON-008", PACK, severity="error")])
    apply_patch(root, NO_SLA)
    report = check(root)
    found = [item for item in of(report, "CON-008") if item.finding.location.startswith(LANDING)]
    assert found, show(of(report, "CON-008"))
    assert {(item.layer, item.finding.severity) for item in found} == {(PACK, "error")}
    assert not report.passed
    assert report.rules["CON-008"].layer == PACK


@pytest.mark.parametrize(("org_file", "pack_file"), [("a_org", "z_pack"), ("z_org", "a_pack")])
def test_org_beats_pack_whatever_the_file_order(root: Path, org_file: str, pack_file: str) -> None:
    write_rules(root, pack_file, [override("CON-008", PACK, severity="error")])
    write_rules(root, org_file, [override("CON-008", "org", severity="warning")])
    apply_patch(root, NO_SLA)
    report = check(root)
    found = [item for item in of(report, "CON-008") if item.finding.location.startswith(LANDING)]
    assert found, show(of(report, "CON-008"))
    assert {(item.layer, item.finding.severity) for item in found} == {("org", "warning")}
    assert report.rules["CON-008"].layer == "org"
    assert report.passed, show([f for f in report.findings if f.waived_by is None])


def test_winning_params_decide(root: Path) -> None:
    """An org NAM-004 that bans only `chan` no longer reports `cnt`, and reports `chan`."""
    banned = {"chan": "channel"}
    write_rules(root, "abbreviations", [override("NAM-004", "org", params={"banned": banned})])
    apply_patch(root, NAME_CNT)
    apply_patch(root, [rename(INPUT, "schema[0].properties[3].name", "chan_code")])
    report = check(root)
    assert [f for f in of(report, "NAM-004") if f.finding.location == order_cnt(root)] == []
    found = at(report, "NAM-004", line_at(root, INPUT, "schema[0].properties[3]"))
    assert found.layer == "org"


def test_winning_applies_to_decides(root: Path) -> None:
    """The org NAM-001 of the example has no odcs:ref, unlike the core one."""
    apply_patch(root, [rename(REFERENCE, "schema[0].properties[1].name", "Channel")])
    assert [f for f in of(check(root), "NAM-001") if f.finding.location.startswith(REFERENCE)] == []
    wider = override("NAM-001", "org")
    wider["applies_to"] = ["odcs:land", "odcs:in", "odcs:mart", "odcs:ref", "transform"]
    wider["params"] = {"pattern": "^[a-z][a-z0-9_]*$", "exempt_kinds": ["sys", "legacy"]}
    apply_patch(root, [{"file": "standards/rules/naming.yaml", "set": "rules[0]", "value": wider}])
    found = at(check(root), "NAM-001", line_at(root, REFERENCE, "schema[0].properties[1]"))
    assert found.layer == "org"


def test_rule_without_plugin_or_catalog_entry_is_a_config_error(root: Path) -> None:
    from harness.errors import ConfigError

    write_rules(root, "custom", [rule_entry("ORG-001", "org", "error")])
    with pytest.raises(ConfigError, match="ORG-001"):
        check(root)


def test_pack_layer_of_a_pack_that_is_not_pinned_is_a_config_error(root: Path) -> None:
    from harness.errors import ConfigError

    write_rules(root, "unpinned", [override("CON-008", "pack:healthcare", severity="error")])
    with pytest.raises(ConfigError, match="pack:healthcare"):
        check(root)


def test_unknown_retention_class_is_an_error(root: Path) -> None:
    """GOV-002 asks for a class; `lint` reports a class that retention.yaml does not define."""
    apply_patch(root, [rename(INPUT, "customProperties[2].value", "keep_forever")])
    report = check(root)
    assert not report.passed
    errors = [
        f
        for f in report.findings
        if f.finding.location.startswith(INPUT)
        and f.finding.severity == "error"
        and f.waived_by is None
        and "keep_forever" in f.finding.message
    ]
    assert errors, show(report.findings)


# --- Waivers --------------------------------------------------------------------------------------


def test_valid_waiver_hides_the_finding_and_names_itself(root: Path) -> None:
    report = check(root)
    found = at(report, "NAM-003", order_date(root))
    assert found.waived_by == "WVR-0001"
    assert found.layer == "org"
    assert report.passed
    assert waiver_findings(report, "error") == []
    assert waiver_findings(report, "warning") == []


def test_waiver_is_valid_on_its_expiry_day(root: Path) -> None:
    write_waivers(root, waiver("2026-12-22"))
    report = check(root)
    assert at(report, "NAM-003", order_date(root)).waived_by == "WVR-0001"
    assert report.passed


def test_expired_waiver_fails(root: Path) -> None:
    write_waivers(root, waiver("2026-12-21"))
    report = check(root)
    assert not report.passed
    expired = waiver_findings(report, "error")
    assert any(
        "WVR-0001" in item.finding.message and "NAM-003" in item.finding.message for item in expired
    ), show(expired)
    original = at(report, "NAM-003", order_date(root))
    assert original.waived_by is None
    assert original.finding.severity == "error"


def test_waiver_expires_by_the_date_given(root: Path) -> None:
    """The example waiver expires on 2027-03-31: the same files fail a day later."""
    assert check(root, today=date(2027, 3, 31)).passed
    later = check(root, today=date(2027, 4, 1))
    assert not later.passed
    assert at(later, "NAM-003", order_date(root)).waived_by is None


def test_unused_waiver_is_a_warning(root: Path) -> None:
    write_waivers(root, waiver("2027-03-31"), WVR_0002)
    report = check(root)
    unused = waiver_findings(report, "warning")
    assert any("WVR-0002" in item.finding.message for item in unused), show(unused)
    assert not any("WVR-0001" in item.finding.message for item in unused)
    assert report.passed


def test_waiver_of_another_column_hides_nothing(root: Path) -> None:
    write_waivers(root, waiver("2027-03-31", target="land.sales.sales_order#modified_at"))
    report = check(root)
    assert at(report, "NAM-003", order_date(root)).waived_by is None
    assert not report.passed
    assert any("WVR-0001" in i.finding.message for i in waiver_findings(report, "warning"))


def test_waiver_of_another_rule_hides_nothing(root: Path) -> None:
    write_waivers(root, waiver("2027-03-31", rule="NAM-001"))
    report = check(root)
    assert at(report, "NAM-003", order_date(root)).waived_by is None
    assert not report.passed


# --- Report ---------------------------------------------------------------------------------------


def test_findings_are_sorted_and_stable(root: Path) -> None:
    apply_patch(root, NAME_CNT)
    apply_patch(root, NO_SLA)
    apply_patch(root, [rename(INPUT, "schema[0].properties[4].name", "cust_id")])
    first, second = check(root), check(root)
    assert first.findings == second.findings
    keys = [(f.finding.location.rpartition(":")[0] or f.finding.location) for f in first.findings]
    assert keys == sorted(keys), "findings are sorted by file"
    for before, after in zip(first.findings, first.findings[1:], strict=False):
        if before.finding.location == after.finding.location:
            assert before.finding.rule <= after.finding.rule


def test_paths_limit_the_report(root: Path) -> None:
    apply_patch(root, NAME_CNT)
    apply_patch(root, [rename(INPUT, "schema[0].properties[4].name", "cust_id")])
    report = check(root, paths=(root / TARGET,))
    locations = [f.finding.location for f in of(report, "NAM-004")]
    assert order_cnt(root) in locations
    assert not [loc for loc in locations if loc.startswith(INPUT)]


# --- Waivers of findings in files that are no artifact --------------------------------------------

ANALYSIS = "migrations/RET-001-monthly-net-revenue/analysis.md"


def test_doc001_is_waived_by_the_migration_id(root: Path) -> None:
    path = root / ANALYSIS
    path.write_text(path.read_text("utf-8").replace("## Risks and open questions", "## Risks"))
    write_waivers(
        root,
        waiver("2027-03-31"),
        waiver("2027-03-31", "DOC-001", "RET-001").replace("WVR-0001", "WVR-0003"),
    )
    report = check(root)
    found = [item for item in of(report, "DOC-001") if item.finding.severity == "error"]
    assert found, "the missing section is reported"
    assert all(item.waived_by == "WVR-0003" for item in found), show(found)
    assert not [item for item in report.findings if item.finding.rule.startswith("V2")]


def test_finding_in_a_plain_file_is_waived_by_its_path(root: Path) -> None:
    (root / "docs" / "en").mkdir(parents=True)
    (root / "docs" / "vi").mkdir(parents=True)
    (root / "docs" / "en" / "only.md").write_text("# Only English\n", encoding="utf-8")
    assert not check(root).passed
    write_waivers(
        root,
        waiver("2027-03-31"),
        waiver("2027-03-31", "DOC-002", "docs/en/only.md").replace("WVR-0001", "WVR-0003"),
    )
    report = check(root)
    assert [item.waived_by for item in of(report, "DOC-002")] == ["WVR-0003"]
    assert not [item for item in report.findings if item.finding.rule.startswith("V2")]
    assert report.passed, show([f for f in report.findings if f.blocking])


def test_waiver_of_a_missing_file_is_a_reference_error(root: Path) -> None:
    write_waivers(
        root,
        waiver("2027-03-31"),
        waiver("2027-03-31", "DOC-002", "docs/en/gone.md").replace("WVR-0001", "WVR-0003"),
    )
    report = check(root)
    assert any(item.finding.rule.startswith("V2") for item in report.findings)
    assert not report.passed
