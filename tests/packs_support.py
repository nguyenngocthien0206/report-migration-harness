"""Helpers for the tests of `pack-framework`: a synthetic pack, pins, lint findings, CLI runs.

Everything here is synthetic. The pack `sample` is complete and valid on its own, so that a test
can break one thing and expect exactly the finding of that thing.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from harness.cli import app
from harness.interfaces import Finding

SAMPLE = "packs/sample"
PACK = f"{SAMPLE}/pack.yaml"
GLOSSARY = f"{SAMPLE}/glossary/terms.yaml"
CHECK = f"{SAMPLE}/checks/non_negative_amount.yaml"
PROFILE = f"{SAMPLE}/parity-profiles/strict_amounts.yaml"
METRIC = f"{SAMPLE}/metrics/widget_total.yaml"
FIXTURES = f"{SAMPLE}/metrics/fixtures/widget_total"
REFERENCE = f"{SAMPLE}/reference-contracts/widgets.odcs.yaml"

PACK_TEXT = """\
name: sample
version: 1.0.0
status: beta
industry: cross_industry
description:
  en: Synthetic pack for the tests of pack-framework.
  vi: Gói tổng hợp cho các kiểm thử của pack-framework.
maintainers:
  - {name: Sample SME, email: sample-sme@example.com, role: owner}
license: MIT
requires: {harness: ">=0.1,<0.2"}
depends_on: []
provides:
  glossary_terms: 2
  metrics: [widget_total]
  reference_contracts: [widgets]
  checks: [non_negative_amount]
  parity_profiles: [strict_amounts]
"""

GLOSSARY_TEXT = """\
terms:
  - id: widget
    term_en: Widget
    term_vi: Tiện ích
    definition_en: A synthetic thing that is counted.
    definition_vi: Một vật tổng hợp được đếm.
    synonyms_en: [gadget]
    synonyms_vi: [đồ vật]
  - id: widget_amount
    term_en: Widget amount
    term_vi: Giá trị tiện ích
    definition_en: The amount of one widget.
    definition_vi: Giá trị của một tiện ích.
    related: [widget]
"""

CHECK_TEXT = """\
id: non_negative_amount
title_en: Amount is not negative
title_vi: Giá trị không âm
description_en: Rows whose amount is below the floor.
description_vi: Các dòng có giá trị nhỏ hơn mức sàn.
severity: error
inputs:
  checked: {amount: number}
params:
  floor: {type: number, default: 0}
sql: |
  select amount from checked where amount < :floor
examples:
  - description: Amounts at or above zero.
    inputs: {checked: [{amount: 1}, {amount: 0}]}
    violations: 0
  - description: One negative amount.
    inputs: {checked: [{amount: -1}, {amount: 2}]}
    violations: 1
"""

PROFILE_TEXT = """\
name: strict_amounts
description_en: Amounts must match to the unit.
description_vi: Giá trị phải khớp đến từng đơn vị.
normalize: {trim_strings: true, case_insensitive_keys: false, null_equals_empty: false}
measures: {abs_tolerance: 0, rel_tolerance: 0}
max_key_mismatch: 0
fail_on_total: true
"""

METRIC_TEXT = """\
id: widget_total
version: 1.0.0
type: simple
entity: widgets
name_en: Widget total
name_vi: Tổng tiện ích
description_en: Sum of widget amounts per day.
description_vi: Tổng giá trị tiện ích theo ngày.
measure: {agg: sum, expr: amount}
time_dimension: event_date
grain: day
unit: count
edge_cases:
  - A day without widgets gives no row.
fixtures:
  - fixtures/widget_total/basic.yaml
  - fixtures/widget_total/boundary.yaml
  - fixtures/widget_total/empty_day.yaml
synonyms_en: [widgets]
synonyms_vi: [tiện ích]
owner_sme: sample-sme@example.com
"""


# A reference contract is validated as ODCS 3.2.0 (semantic-layer). `name: widgets` occurs once.
REFERENCE_TEXT = """\
apiVersion: v3.2.0
kind: DataContract
id: ref.sample.widgets
name: widgets
version: 1.0.0
status: active
schema:
  - name: "widgets"
    physicalType: table
    properties:
      - {name: event_date, logicalType: date, required: true}
      - {name: amount, logicalType: integer, required: true}
"""


def fixture_text(amounts: list[int], expected: str) -> str:
    """Return a metric fixture of `widget_total`."""
    rows = "".join(f'    - {{event_date: "2026-01-05", amount: {a}}}\n' for a in amounts)
    return (
        "description: Synthetic case.\n"
        f"inputs:\n  widgets:\n{rows}"
        f"expected: {expected}\n"
        "tolerance: {abs: 0}\n"
    )


SAMPLE_FILES = {
    PACK: PACK_TEXT,
    GLOSSARY: GLOSSARY_TEXT,
    CHECK: CHECK_TEXT,
    PROFILE: PROFILE_TEXT,
    METRIC: METRIC_TEXT,
    f"{FIXTURES}/basic.yaml": fixture_text([2, 3], '[{event_date: "2026-01-05", widget_total: 5}]'),
    f"{FIXTURES}/boundary.yaml": fixture_text([0], '[{event_date: "2026-01-05", widget_total: 0}]'),
    f"{FIXTURES}/empty_day.yaml": fixture_text([], "[]").replace("  widgets:\n", "  widgets: []\n"),
    REFERENCE: REFERENCE_TEXT,
}


def write(root: Path, path: str, text: str) -> None:
    """Write a file and the folders above it."""
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def replace_once(root: Path, path: str, old: str, new: str) -> None:
    """Replace a text that occurs exactly once."""
    target = root / path
    text = target.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {path}"
    target.write_text(text.replace(old, new), encoding="utf-8")


def add_sample(root: Path) -> None:
    """Add the valid synthetic pack `sample` to a project."""
    for path, text in SAMPLE_FILES.items():
        write(root, path, text)


def set_pins(root: Path, pins: list[tuple[str, str]]) -> None:
    """Replace the `packs` block of `harness.yaml`."""
    path = root / "harness.yaml"
    text = path.read_text(encoding="utf-8")
    block = "packs:\n" + "".join(f'  - {{name: {n}, version: "{v}"}}\n' for n, v in pins)
    new, count = re.subn(r"^packs:.*\n(?:  - .*\n)+", block, text, flags=re.M)
    assert count == 1, "no packs block in harness.yaml"
    path.write_text(new, encoding="utf-8")


def pack_yaml(
    name: str,
    version: str = "1.0.0",
    depends_on: tuple[tuple[str, str], ...] = (),
    harness: str = ">=0.1,<0.2",
    status: str = "beta",
) -> str:
    """Return a minimal valid `pack.yaml`."""
    deps = "".join(f'  - {{name: {n}, version: "{v}"}}\n' for n, v in depends_on)
    return (
        f"name: {name}\nversion: {version}\nstatus: {status}\nindustry: cross_industry\n"
        "description: {en: Synthetic pack., vi: Gói tổng hợp.}\n"
        "maintainers:\n  - {name: Sample SME, email: sample-sme@example.com, role: owner}\n"
        f'license: MIT\nrequires: {{harness: "{harness}"}}\n'
        + (f"depends_on:\n{deps}" if deps else "depends_on: []\n")
        + "provides: {}\n"
    )


def lint_findings(root: Path, under: str = f"{SAMPLE}/") -> list[Finding]:
    """Lint the whole project and return the findings located under a folder."""
    from harness.core.lint import lint

    return [f for f in lint(root).findings if f.location.startswith(under)]


def located(findings: list[Finding], file: str, rule: str, *texts: str) -> list[Finding]:
    """Return the error findings of one rule at one file whose message or hint has all texts."""
    return [
        f
        for f in findings
        if f.location.partition(":")[0] == file
        and f.rule == rule
        and f.severity == "error"
        and all(text in f"{f.message}\n{f.hint}" for text in texts)
    ]


def expect(root: Path, file: str, rule: str, *texts: str) -> list[Finding]:
    """Assert at least one finding of a rule at a file, mentioning all texts."""
    findings = lint_findings(root)
    found = located(findings, file, rule, *texts)
    assert found, f"no {rule} with {texts} at {file}; findings under {SAMPLE}: {findings}"
    return found


# --- Git -----------------------------------------------------------------------------------------

IGNORES = "__pycache__/\n*.tmp\n"


def init_git(root: Path, ignores: str = IGNORES) -> None:
    """Make a folder a Git work tree with a `.gitignore`, and commit everything.

    Call `git_repo.isolate` first, so that the code under test does not read the user's Git config.
    """
    from git_repo import GitRepo

    (root / ".gitignore").write_text(ignores, encoding="utf-8")
    repo = GitRepo(root)
    repo.git("init", "-q", "-b", "main", "--template=")
    repo.commit()


# --- the command line -----------------------------------------------------------------------------

# Variables that would make the caller an agent or change the mode. Every run goes without them.
CLEAN: dict[str, str | None] = {
    "HARNESS_AGENT": None,
    "CLAUDE_CODE_CHILD_SESSION": None,
    "HARNESS_MODE": None,
    "AGENT_CMD": None,
}


@dataclass(frozen=True)
class Run:
    """What a command printed and its exit code."""

    code: int
    stdout: str
    stderr: str

    @property
    def data(self) -> Any:
        """The JSON document on stdout."""
        return json.loads(self.stdout)

    @property
    def text(self) -> str:
        """Everything printed."""
        return self.stdout + self.stderr


def harness(root: Path, *args: str, code: int = 0, as_json: bool = True) -> Run:
    """Run one command in this process and check its exit code."""
    full = [*args, "--root", str(root), *(["--json"] if as_json else [])]
    result = CliRunner().invoke(app, full, env=CLEAN)
    crashed = result.exception is not None and not isinstance(result.exception, SystemExit)
    assert not crashed, f"{args} raised {result.exception!r}"
    run = Run(result.exit_code, result.stdout, result.stderr)
    assert run.code == code, f"{args} gave {run.code}, not {code}:\n{run.stdout}\n{run.stderr}"
    return run
