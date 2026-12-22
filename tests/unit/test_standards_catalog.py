"""The core catalog of `standards` covers SPEC 14; every rule has exactly one place that checks it.

Groups (plan of the problem `standards`):
1. PLUGINS: checked by `harness standards check`, each with a golden file;
2. ELSEWHERE: checked by another command (`harness guard`, `harness signoff check`, CI, pytest);
3. OWNED_BY: the open problem that will implement it, which mentions the id;
4. RESERVED: NAM-002, until a change request (Q-054).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from standards_support import GOLDEN, ROOT, registered_plugins

SPEC = ROOT / "docs" / "SPEC.md"
PROBLEMS = ROOT / "docs" / "problems"
CATALOG = ROOT / "src" / "harness" / "core" / "standards" / "catalog"

_ROW = re.compile(r"^\|\s*([A-Z]{3})-(\d{3})(?:\.\.(\d{3}))?\s*\|\s*([^|]+?)\s*\|")


def spec_rows() -> dict[str, str]:
    """Return every rule id of the table of SPEC 14 with the severity text of its row."""
    text = SPEC.read_text(encoding="utf-8")
    start = text.index("\n## 14. Standards")
    end = text.index("\n## 15. ", start)
    rows: dict[str, str] = {}
    for line in text[start:end].splitlines():
        match = _ROW.match(line)
        if not match:
            continue
        family, first, last, severity = match.groups()
        for number in range(int(first), int(last or first) + 1):
            rows[f"{family}-{number:03d}"] = severity
    return rows


SPEC_IDS = sorted(spec_rows())

EXPECTED_PLUGINS = frozenset(
    [f"CON-{n:03d}" for n in range(1, 12)]
    + [f"PRD-{n:03d}" for n in range(1, 5)]
    + [f"ING-{n:03d}" for n in range(1, 5)]
    + [f"TRF-{n:03d}" for n in range(1, 6)]
    + ["NEU-001", "NEU-002", "NAM-001", "NAM-003", "NAM-004", "MOD-004", "MOD-005", "SQL-001"]
    + ["PAR-001", "PAR-002", "PAR-003", "SEC-002", "DOC-001", "DOC-002", "REC-002"]
    + ["GOV-002", "GOV-003", "GOV-004", "DLV-002", "RPT-001", "PCK-001", "PCK-002"]
)
EXPECTED_ELSEWHERE = {
    "PCK-003": "harness guard",
    "CON-012": "harness guard",
    "SGN-001": "harness signoff check",
    "SGN-002": "harness signoff check",
    "SGN-003": "harness signoff check",
    "SGN-004": "harness signoff check",
    "NEU-003": "ci.yml lint-imports",
    "SEC-003": "pytest",
}
EXPECTED_OWNED_BY = {
    "REC-001": "reconciliation",
    "REC-003": "reconciliation",
    "SEC-001": "agent-runtime",
    "NEU-004": "docs-and-ci",
    "PHY-001": "platform-rendering",
    "GOV-001": "access-and-privacy",
    "PRV-001": "access-and-privacy",
    "TRF-006": "modeling-patterns",
    "TRF-007": "modeling-patterns",
    "RDM-001": "reference-data",
    "DLV-001": "deliveries",
    "PRS-001": "excel-logic-extraction",
    "LGC-003": "excel-logic-extraction",
    "LGC-001": "legacy-oracle",
    "LGC-002": "legacy-oracle",
    "RPT-002": "report-layer",
    "PAR-004": "parity",
}


def test_spec_table_is_parsed() -> None:
    """Guard of the parser: SPEC 14 has 72 ids, ranges expanded."""
    ids = spec_rows()
    assert len(ids) == 72, len(ids)
    assert {"CON-001", "CON-012", "NAM-002", "SEC-003", "RPT-002", "SQL-001"} <= set(ids)


def test_every_spec_id_is_in_the_core_catalog_or_reserved() -> None:
    from harness.core.standards.catalog import core_rules
    from harness.core.standards.registry import RESERVED

    rules = core_rules()
    assert frozenset({"NAM-002"}) == RESERVED
    missing = [rule for rule in SPEC_IDS if rule not in rules and rule not in RESERVED]
    assert not missing, f"SPEC 14 ids without a core rule: {missing}"
    assert not RESERVED & set(rules), "a reserved id has no rule yet"
    extra = sorted(set(rules) - set(SPEC_IDS))
    assert not extra, f"core rules that SPEC 14 does not list: {extra}"
    assert len(rules) == 71


def test_core_rules_are_of_layer_core() -> None:
    from harness.core.artifacts.knowledge import Rule
    from harness.core.standards.catalog import core_rules

    for rule_id, rule in core_rules().items():
        assert isinstance(rule, Rule)
        assert rule.id == rule_id
        assert rule.layer == "core", rule_id
        assert rule.message.strip() and rule.fix_hint.strip() and rule.rationale.strip()


def test_core_severity_matches_spec_where_the_spec_gives_one() -> None:
    """A row with one severity fixes it; `error/warning` rows leave it to the catalog."""
    from harness.core.standards.catalog import core_rules

    rules = core_rules()
    for rule_id, text in spec_rows().items():
        if rule_id not in rules or "/" in text:
            continue
        expected = "warning" if text.startswith("warning") else "error"
        assert rules[rule_id].severity == expected, (rule_id, text)


def test_catalog_files_parse_as_rule_files() -> None:
    from harness.core.artifacts.knowledge import RuleFile
    from harness.core.loading import parse_yaml

    files = sorted(CATALOG.glob("*.yaml"))
    assert files
    seen: set[str] = set()
    for path in files:
        parsed = RuleFile.model_validate(parse_yaml(path.read_text(encoding="utf-8")).data)
        ids = [rule.id for rule in parsed.rules]
        assert not seen & set(ids), f"{path.name} repeats {sorted(seen & set(ids))}"
        seen.update(ids)


def test_every_id_is_in_exactly_one_group() -> None:
    from harness.core.standards.catalog import core_rules
    from harness.core.standards.registry import ELSEWHERE, OWNED_BY, RESERVED

    PLUGINS = registered_plugins()

    groups = {"PLUGINS": set(PLUGINS), "ELSEWHERE": set(ELSEWHERE), "OWNED_BY": set(OWNED_BY)}
    for rule_id in sorted(core_rules()):
        holders = [name for name, ids in groups.items() if rule_id in ids]
        assert len(holders) == 1, f"{rule_id} is in {holders or 'no group'}"
    for name, ids in groups.items():
        assert not ids & RESERVED, f"reserved id in {name}"
        assert ids <= set(core_rules()), f"{name} has ids outside the catalog"


def test_groups_follow_the_plan() -> None:
    from harness.core.standards.registry import ELSEWHERE, OWNED_BY

    PLUGINS = registered_plugins()

    assert set(PLUGINS) == EXPECTED_PLUGINS
    assert dict(ELSEWHERE) == EXPECTED_ELSEWHERE
    assert dict(OWNED_BY) == EXPECTED_OWNED_BY
    assert all(callable(plugin) for plugin in PLUGINS.values())


@pytest.mark.parametrize("rule_id", sorted(EXPECTED_OWNED_BY))
def test_owned_rule_points_to_an_open_problem_that_mentions_it(rule_id: str) -> None:
    from harness.core.standards.registry import OWNED_BY

    slug = OWNED_BY[rule_id]
    path = PROBLEMS / f"{slug}.md"
    assert path.is_file(), f"{rule_id}: no problem docs/problems/{slug}.md"
    text = path.read_text(encoding="utf-8")
    status = re.search(r"^- \*\*Status:\*\* (\S+)", text, re.MULTILINE)
    assert status and status.group(1) == "open", f"{slug} is not open"
    assert rule_id in text, f"docs/problems/{slug}.md does not mention {rule_id}"


def test_every_plugin_has_a_golden_file() -> None:
    PLUGINS = registered_plugins()

    goldens = {path.stem for path in GOLDEN.glob("*.yaml")}
    assert sorted(set(PLUGINS) - goldens) == [], "plugins without golden"
    assert sorted(goldens - set(PLUGINS)) == [], "golden files of rules without plugin"


def test_golden_folder_matches_the_plan_without_the_code() -> None:
    """Does not import the registry, so it runs before the implementation exists."""
    goldens = {path.stem for path in GOLDEN.glob("*.yaml")}
    assert goldens == EXPECTED_PLUGINS
    assert Path(GOLDEN).is_dir()
