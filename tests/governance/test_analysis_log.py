"""The diagnosis log of an approved analysis may grow, and nothing else may change (Q-143).

G1 approves `analysis.md`, but "Parity diagnosis log" is written afterwards, while verify runs.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from signoff_support import LOG

from harness.core.governance.evidence import still_approved
from harness.core.oracle import file_digest
from harness.core.project import Project

PATH = "migrations/RET-001-x/analysis.md"
HEAD = f"""# RET-001

## Business rules
- Pending orders count.

{LOG}
"""
APPROVED = {
    "empty log": HEAD,
    "a log": HEAD + "- Run 1: red.\n- Run 2: green.\n",
    "no newline at the end": HEAD + "- Run 1: red.",
}


def judged(root: Path, approved: str, now: str, path: str = PATH) -> bool:
    """Approve one text, write another, and ask whether the approval still counts."""
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(approved, encoding="utf-8")
    sha256 = file_digest(file)
    file.write_text(now, encoding="utf-8")
    return still_approved(Project.load(root), path, sha256)


@pytest.mark.parametrize("name", APPROVED)
@pytest.mark.parametrize(
    "more",
    [
        "",
        "- Run 3: green.\n",
        "- Run 3: red.\n\n  Hypothesis: filter.\n- Run 4: green.\n",
        "### Run 3\n",
        "- Run 3: 5 < 6 rows, `region <> 'HN'`, see [the run](evidence/results.json).\n",
    ],
)
def test_the_log_may_grow(tmp_path: Path, name: str, more: str) -> None:
    approved = APPROVED[name]
    gap = "" if approved.endswith("\n") or not more else "\n"
    assert judged(tmp_path, approved, approved + gap + more)


@pytest.mark.parametrize("line_end", ["\r\n", "\n"])
def test_line_ends_make_no_difference(tmp_path: Path, line_end: str) -> None:
    now = (HEAD + "- Run 1: green.\n").replace("\n", line_end)
    file = tmp_path / PATH
    file.parent.mkdir(parents=True)
    file.write_text(HEAD, encoding="utf-8")
    sha256 = file_digest(file)
    file.write_bytes(now.encode("utf-8"))
    assert still_approved(Project.load(tmp_path), PATH, sha256)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Pending orders count.", "Pending orders do not count."),
        ("- Run 1: red.\n", ""),  # an approved line of the log
        ("Run 1: red.", "Run 1: green."),
        ("Run 2: green.\n", "Run 2: green, almost.\n"),
        (LOG, "## Log"),
        (f"{LOG}\n", f"- One more rule.\n\n{LOG}\n"),
    ],
)
def test_nothing_else_may_change(tmp_path: Path, old: str, new: str) -> None:
    approved = APPROVED["a log"]
    assert approved.count(old) == 1
    now = approved.replace(old, new) + "- Run 3: green.\n"
    assert not judged(tmp_path, approved, now)


@pytest.mark.parametrize(
    "more",
    [
        "## Business rules\n- Pending orders do not count.\n",
        "# Business rules\n",
        "   ## Business rules\n",
        "Business rules\n===\n- Pending orders do not count.\n",
        "Business rules\n---\n",
        f"## Business rules\n- Pending orders do not count.\n\n{LOG}\n- Run 3: green.\n",
        "<h2>Business rules</h2>\n",
        "<!--\n",
        "[rule]: https://example.com 'Pending orders do not count.'\n",
        "> <!-- x\n",
        "- <!-- hide\n",
        "Run 3 <!-- hide\n",
        "1. <details>\n",
        "> [rule]: https://example.com\n",
        "- > [rule\nname]: https://example.com\n",
    ],
)
def test_the_log_opens_no_new_section(tmp_path: Path, more: str) -> None:
    """A rule that is written below the log would look approved."""
    assert not judged(tmp_path, APPROVED["a log"], APPROVED["a log"] + more)


def test_a_log_in_the_middle_does_not_grow(tmp_path: Path) -> None:
    approved = HEAD + "- Run 1: red.\n\n## Risks\n- None.\n"
    now = approved.replace("- Run 1: red.\n", "- Run 1: red.\n- Run 2: green.\n")
    assert not judged(tmp_path, approved, now)
    assert not judged(tmp_path, approved, approved + "- Another risk.\n")


@pytest.mark.parametrize("path", ["migrations/RET-001-x/notes.md", "docs/analysis.md"])
def test_only_the_analysis_of_a_migration_has_a_log(tmp_path: Path, path: str) -> None:
    assert not judged(tmp_path, HEAD, HEAD + "- Run 1: green.\n", path)


def test_a_removed_analysis_is_not_approved(tmp_path: Path) -> None:
    assert not still_approved(Project.load(tmp_path), PATH, "0" * 64)
