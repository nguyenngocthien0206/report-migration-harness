"""Files that cannot be read give a finding with a line, never a traceback."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from harness.core.lint import lint

type Expect = Callable[..., None]

WAVE = "waves/wave-1.yaml"
EVIDENCE = "migrations/RET-001-monthly-net-revenue/evidence/summary.json"
CONTRACT = "catalog/contracts/input/in.sales.orders.odcs.yaml"


@pytest.mark.parametrize(
    ("content", "line"),
    [
        ("id: wave-1\ntitle: One\nid: wave-2\n", 3),  # the second value would win silently
        ("id: wave-1\nnested: {a: 1, a: 2}\n", 2),
        ("id: wave-1\n---\nid: wave-2\n", None),  # the second document would be ignored
        ("id: wave-1\nnested:\n\ta: 1\n", 3),
        ("id: wave-1\n1: one\n", 2),
        ("id: wave-1\ntrue: one\n", 2),
        ("id: wave-1\nnull: one\n", 2),
        ("id: wave-1\n[a, b]: one\n", 2),
        ("id: wave-1\ntitle: [One\n", None),
        ('id: wave-1\ntitle: "One\n', None),
        ("id: wave-1\ntitle: a: b\n", 2),
        ("id: wave-1\ntitle: *missing\n", 2),
    ],
)
def test_unreadable_yaml_is_a_syntax_finding(
    project: Path, expect_finding: Expect, content: str, line: int | None
) -> None:
    (project / WAVE).write_text(content, encoding="utf-8")
    expect_finding(WAVE, "V2/syntax", line=line)


def test_syntax_rule_is_the_same_for_every_kind(project: Path, expect_finding: Expect) -> None:
    text = (project / CONTRACT).read_text(encoding="utf-8")
    (project / CONTRACT).write_text(f"{text}version: 2.0.0\n", encoding="utf-8")
    expect_finding(CONTRACT, "V2/syntax", "version", line=text.count("\n") + 1)


@pytest.mark.parametrize(
    "content",
    ['{"status": "pass",}', '{"status": "pass"', '{"status": "pass", "status": "fail"}', "pass"],
)
def test_unreadable_json_is_a_syntax_finding(
    project: Path, expect_finding: Expect, content: str
) -> None:
    (project / EVIDENCE).write_text(content, encoding="utf-8")
    expect_finding(EVIDENCE, "V2/syntax")


@pytest.mark.parametrize("file", [WAVE, EVIDENCE])
def test_file_that_is_not_utf8_is_a_syntax_finding(
    project: Path, expect_finding: Expect, file: str
) -> None:
    (project / file).write_bytes(b"id: wave-1\ntitle: \xff\xfe\n")
    expect_finding(file, "V2/syntax")


def test_sql_that_is_not_utf8_is_a_syntax_finding(project: Path, expect_finding: Expect) -> None:
    file = "transforms/mart/retail/mart_monthly_net_revenue.sql"
    (project / file).write_bytes(b"select '\xff' as a from orders\n")
    expect_finding(file, "V2/syntax")


@pytest.mark.parametrize("file", [WAVE, EVIDENCE, CONTRACT, "harness.yaml"])
@pytest.mark.parametrize("content", ["", "\n", "[]", "3"])
def test_file_without_an_object_is_reported(project: Path, file: str, content: str) -> None:
    (project / file).write_text(content, encoding="utf-8")
    rules = {f.rule for f in lint(project, (project / file,)).findings}
    assert rules
    assert rules <= {"V2/syntax", "V2/schema", "CON-001", "CON-009"}


@pytest.mark.parametrize("content", ["# only a comment\n", "just text\n", "--- \n...\n"])
def test_yaml_without_a_mapping_is_reported(project: Path, content: str) -> None:
    (project / WAVE).write_text(content, encoding="utf-8")
    assert {f.rule for f in lint(project, (project / WAVE,)).findings} <= {
        "V2/syntax",
        "V2/schema",
    }
    assert not lint(project, (project / WAVE,)).passed


def test_yaml_tag_never_runs_code(project: Path, tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    content = f"id: wave-1\ntitle: !!python/object/apply:os.mkdir ['{marker}']\n"
    (project / WAVE).write_text(content, encoding="utf-8")
    assert not lint(project).passed
    assert not marker.exists()


def test_unreadable_file_does_not_hide_the_others(
    project: Path, edit: Callable[[str, str, str], int], expect_finding: Expect
) -> None:
    (project / WAVE).write_text("id: [\n", encoding="utf-8")
    delivery = "deliveries/ret_001_monthly_excel.delivery.yaml"
    line = edit(delivery, "retention: delivery_short", "retention: nothing")
    expect_finding(delivery, "V2/reference", "nothing", line=line)
    expect_finding(WAVE, "V2/syntax")
