"""Golden fixtures of every rule that `harness standards check` runs (problem `standards`).

Solved when: every rule has passing and failing golden fixtures.

Each `tests/golden/standards/<ID>.yaml` patches a copy of the example project. A `fail` case must
report exactly the expected findings of that rule (location, layer, severity, waiver), and no
other unwaived finding of it. A `pass` case must report no unwaived finding of that rule; its
optional `expect` lists findings that are reported but waived.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from harness.core.loading import parse_yaml
from standards_support import (
    GOLDEN,
    TODAY,
    apply_patch,
    copy_examples,
    finding_matches,
    resolve,
    show,
)

CASE_KEYS = {"name", "patch", "expect"}
EXPECT_KEYS = {"location", "file", "at", "layer", "severity", "waived_by", "message"}
OPERATION_KEYS = {"file", "set", "value", "remove", "write", "delete"}


def load_golden(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = parse_yaml(path.read_text(encoding="utf-8")).data
    return data


GOLDENS = sorted(GOLDEN.glob("*.yaml"))
CASES = [
    pytest.param(path.stem, outcome, index, id=f"{path.stem}-{outcome}-{case['name']}")
    for path in GOLDENS
    for outcome in ("fail", "pass")
    for index, case in enumerate(load_golden(path).get(outcome) or [])
]


@pytest.mark.parametrize("path", GOLDENS, ids=[path.stem for path in GOLDENS])
def test_golden_file_is_well_formed(path: Path) -> None:
    data = load_golden(path)
    assert set(data) <= {"rule", "fail", "pass"}, sorted(data)
    assert data["rule"] == path.stem
    assert data.get("fail"), f"{path.name} needs at least one failing case"
    assert data.get("pass"), f"{path.name} needs at least one passing case"
    names = [case["name"] for outcome in ("fail", "pass") for case in data[outcome]]
    assert len(names) == len(set(names)), "case names must be unique"
    for outcome in ("fail", "pass"):
        for case in data[outcome]:
            assert set(case) <= CASE_KEYS, (case["name"], sorted(case))
            assert isinstance(case.get("patch"), list), case["name"]
            for operation in case["patch"]:
                assert set(operation) <= OPERATION_KEYS, (case["name"], operation)
                assert "file" in operation, (case["name"], operation)
            for expected in case.get("expect") or []:
                assert set(expected) <= EXPECT_KEYS, (case["name"], expected)
                assert ("location" in expected) != ("file" in expected), (case["name"], expected)
                assert "at" not in expected or "file" in expected, (case["name"], expected)
            if outcome == "fail":
                assert case.get("expect"), f"{case['name']}: a failing case says what it expects"
            else:
                waived = [e for e in case.get("expect") or [] if e.get("waived_by")]
                assert waived == list(case.get("expect") or []), (
                    f"{case['name']}: a passing case may only expect waived findings"
                )


def test_golden_example_project_is_a_pass_of_every_rule() -> None:
    """The plain example project is a passing case of every rule."""
    for path in GOLDENS:
        cases = load_golden(path).get("pass") or []
        assert any(case["patch"] == [] for case in cases), f"{path.name}: no plain example case"


@pytest.mark.parametrize(("rule", "outcome", "index"), CASES)
def test_golden_case(rule: str, outcome: str, index: int, tmp_path: Path) -> None:
    from harness.core.standards import check_standards

    if rule == "SQL-001" and shutil.which("sqlfluff") is None:
        pytest.skip("sqlfluff is not installed (extra `sqlfluff`)")
    case = load_golden(GOLDEN / f"{rule}.yaml")[outcome][index]
    root = copy_examples(tmp_path / "project")
    apply_patch(root, case["patch"])

    report = check_standards(root, today=TODAY)

    assert rule in report.rules, f"{rule} is not an effective rule of the project"
    severity = report.rules[rule].rule.severity
    found = [item for item in report.findings if item.finding.rule == rule]
    expected = [resolve(root, item) for item in case.get("expect") or []]
    for item in expected:
        assert any(finding_matches(f, item, severity) for f in found), (
            f"{case['name']}: expected {item}, got:\n{show(found)}"
        )
    unwaived = [f for f in found if f.waived_by is None]
    unexpected = [f for f in unwaived if not any(finding_matches(f, e, severity) for e in expected)]
    assert not unexpected, f"{case['name']}: unexpected {rule} findings:\n{show(unexpected)}"
    placeholders = [
        f"{{{name}}}" for name in re.findall(r"\{(\w+)\}", report.rules[rule].rule.message)
    ]
    for result in found:
        # An agent needs a precise "no": the rule id, a message and a fix hint.
        assert result.finding.message.strip(), f"{rule} finding without a message"
        assert result.finding.hint.strip(), f"{rule} finding without a fix hint"
        for placeholder in placeholders:
            assert placeholder not in result.finding.message, result.finding.message
    if outcome == "pass":
        assert not unwaived
