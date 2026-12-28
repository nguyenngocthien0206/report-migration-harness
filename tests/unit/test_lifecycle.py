"""State changes of a migration (SPEC 9): what is refused, recorded and left untouched."""

from __future__ import annotations

import datetime as dt
import difflib
from pathlib import Path
from typing import Any

import pytest

from git_repo import (
    ANALYSIS,
    BUNDLE,
    LEGACY,
    LEGACY_SQL,
    MANIFEST,
    MART_SQL,
    TARGET,
    append_history,
    put_at_state,
    replace_once,
)
from harness.core.lifecycle import set_state
from harness.core.lint import lint
from harness.core.loading import parse_yaml
from harness.core.oracle import oracle_hash
from harness.core.project import Artifact, Project
from harness.errors import CheckFailedError, ConfigError, HarnessError

NOW = dt.datetime(2026, 12, 24, 9, 30, 15, 987654, tzinfo=dt.timezone(dt.timedelta(hours=7)))
HUMAN = "retail-owner@example.com"
AGENT = "agent:claude"


class Gates:
    """Sign-off check with a fixed answer that remembers what it was asked."""

    def __init__(self, reason: str | None = None) -> None:
        self.reason = reason
        self.asked: list[tuple[str, str]] = []

    def __call__(self, project: Project, manifest: Artifact, gate: str) -> str | None:
        self.asked.append((manifest.path, gate))
        return self.reason


def read(root: Path) -> dict[str, Any]:
    data = parse_yaml((root / MANIFEST).read_text(encoding="utf-8")).data
    assert isinstance(data, dict)
    return data


def move(
    root: Path,
    to: str,
    by: str = HUMAN,
    note: str | None = None,
    gates: Gates | None = None,
) -> str:
    return set_state(root, "RET-001", to, by=by, note=note, now=NOW, gates=gates)


def refused(
    root: Path,
    to: str,
    by: str = HUMAN,
    note: str | None = "because",
    gates: Gates | None = None,
    error: type[HarnessError] = CheckFailedError,
) -> str:
    """Expect a refusal that leaves the file byte-identical, and return the message."""
    before = (root / MANIFEST).read_bytes()
    with pytest.raises(error) as caught:
        move(root, to, by, note, gates)
    assert (root / MANIFEST).read_bytes() == before
    assert str(caught.value)
    return str(caught.value)


# --- what a successful change writes --------------------------------------------------------------


def test_bundle_moves_the_migration_to_extracted(project: Path) -> None:
    put_at_state(project, "inventoried")
    assert move(project, "extracted", AGENT) == "inventoried"
    data = read(project)
    assert data["status"] == "extracted"
    assert len(data["history"]) == 2
    entry = {key: value for key, value in data["history"][-1].items() if value is not None}
    # 09:30 in Vietnam is 02:30 UTC.
    assert entry == {
        "from": "inventoried",
        "to": "extracted",
        "at": "2026-12-24T02:30:15Z",
        "by": AGENT,
    }


def test_changed_manifest_is_still_valid(project: Path) -> None:
    put_at_state(project, "inventoried")
    before = {(f.rule, f.message) for f in lint(project, [project / MANIFEST]).findings}
    move(project, "extracted")
    assert {(f.rule, f.message) for f in lint(project, [project / MANIFEST]).findings} == before


@pytest.mark.parametrize(
    ("start", "state", "gate"),
    [("extracted", "analyzed", "G1"), ("ingestion_ready", "specified", "G2")],
)
def test_gated_state_records_the_oracle_hash(
    project: Path, start: str, state: str, gate: str
) -> None:
    put_at_state(project, start)
    (project / TARGET).write_bytes((project / TARGET).read_bytes() + b"# last draft\n")
    expected = oracle_hash(Project.load(project), "RET-001", state)
    gates = Gates()
    assert move(project, state, gates=gates) == start
    assert set(gates.asked) == {(MANIFEST, gate)}
    entry = read(project)["history"][-1]
    assert entry["to"] == state
    assert entry["oracle_hash"] == expected
    assert not [f for f in lint(project).findings if f.rule == "V2/oracle"]


BLOCK_STYLE = """\
history:
  - from: null
    to: inventoried
    at: "2026-12-18T02:00:00Z"
    by: harness   # scaffolded
"""
UNINDENTED = """\
history:   # newest last
- {from: null, to: inventoried, at: '2026-12-18T02:00:00Z', by: harness}
"""


@pytest.mark.parametrize("layout", ["as is", "block style", "unindented", "at the end", "crlf"])
def test_only_status_and_history_lines_change(project: Path, layout: str) -> None:
    put_at_state(project, "inventoried")
    path = project / MANIFEST
    replace_once(path, "status: inventoried\n", "status: inventoried   # moved by the harness\n")
    text = path.read_text(encoding="utf-8")
    start, end = text.index("history:\n"), text.index("\nlegacy:\n")
    if layout == "block style":
        text = text[:start] + BLOCK_STYLE + text[end:]
    elif layout == "unindented":
        text = text[:start] + UNINDENTED + text[end:]
    elif layout == "at the end":  # without a last line break
        text = text[:start] + text[end:] + text[start:end].rstrip("\n")
    elif layout == "crlf":
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))

    move(project, "extracted", note="first try")

    new = path.read_bytes().decode("utf-8")
    data = read(project)
    assert data["status"] == "extracted"
    assert [entry["to"] for entry in data["history"]] == ["inventoried", "extracted"]
    assert data["history"][-1]["note"] == "first try"
    if layout == "crlf":
        assert new.count("\n") == new.count("\r\n")
    old_lines, new_lines = text.splitlines(), new.splitlines()
    diff = list(difflib.ndiff(old_lines, new_lines))
    assert [line for line in diff if line.startswith("- ")] == [
        "- status: inventoried   # moved by the harness"
    ]
    added = [line[2:] for line in diff if line.startswith("+ ")]
    assert "status: extracted   # moved by the harness" in added
    # The other new lines are one block, right behind the old history.
    added.remove("status: extracted   # moved by the harness")
    last_old = max(i for i, line in enumerate(old_lines) if "by: harness" in line)
    assert added
    assert new_lines[last_old + 1 : last_old + 1 + len(added)] == added


@pytest.mark.parametrize(
    "note",
    [
        'He said: "wait" # not yet, {a: 1}, [b]',
        "it's 50% done\\n",
        "đối soát tháng 2",
        "first line\nstatus: approved\nhistory: []",
        "null",
        "x" * 300,
    ],
)
def test_note_is_kept_exactly(project: Path, note: str) -> None:
    move(project, "blocked", note=note)
    data = read(project)
    assert data["status"] == "blocked"
    assert len(data["history"]) == 10
    assert data["history"][-1]["note"] == note


# --- forward --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "to"),
    [
        ("inventoried", "analyzed"),
        ("inventoried", "approved"),
        ("extracted", "ingestion_ready"),
        ("extracted", "specified"),
        ("analyzed", "specified"),
        ("approved", "cut_over"),
    ],
)
def test_state_cannot_be_skipped(project: Path, start: str, to: str) -> None:
    put_at_state(project, start)
    refused(project, to, gates=Gates())


@pytest.mark.parametrize("state", ["extracted", "approved"])
def test_same_state_is_no_change(project: Path, state: str) -> None:
    put_at_state(project, state)
    refused(project, state, gates=Gates())


def test_extracted_needs_the_bundle(project: Path) -> None:
    put_at_state(project, "inventoried")
    (project / BUNDLE).unlink()
    assert "bundle" in refused(project, "extracted")


def test_extracted_needs_the_definition_file(project: Path) -> None:
    put_at_state(project, "inventoried")
    (project / LEGACY_SQL).unlink()
    assert "vw_ExportMonthlyRevenue.sql" in refused(project, "extracted")


@pytest.mark.parametrize(
    ("old", "new"),
    [("parse_status: complete", "parse_status: perhaps"), ("parameters: []", "parameters: [")],
)
def test_extracted_needs_a_valid_bundle(project: Path, old: str, new: str) -> None:
    put_at_state(project, "inventoried")
    replace_once(project / BUNDLE, old, new)
    refused(project, "extracted")


@pytest.mark.parametrize(("file", "word"), [(ANALYSIS, "analysis.md"), (LEGACY, "contract")])
def test_analyzed_needs_its_documents(project: Path, file: str, word: str) -> None:
    put_at_state(project, "extracted")
    (project / file).unlink()
    assert word in refused(project, "analyzed", gates=Gates())


# SPEC 9 criteria that a later problem checks. The message says which one. `implemented` is
# checked since `verify-pipeline` (tests/unit/test_lifecycle_verify.py), `ingestion_ready` since
# `reconciliation` (tests/unit/test_recon_lifecycle.py), `verified` since `agent-runtime`
# (tests/unit/test_lifecycle_verify.py).
NOT_YET = {
    "uat": ("verified", ("uat-and-environments",)),
    "approved": ("uat", ("uat-and-environments",)),
    "shadow": ("approved", ("uat-and-environments",)),
    "cut_over": ("shadow", ("operations",)),
    "retired": ("cut_over", ("operations",)),
}


@pytest.mark.parametrize("to", NOT_YET)
def test_unchecked_criteria_refuse_and_name_the_problem(project: Path, to: str) -> None:
    start, problems = NOT_YET[to]
    put_at_state(project, start)
    message = refused(project, to, gates=Gates())
    assert all(problem in message for problem in problems)
    # V13, L0 and L1 are checked since `reconciliation`: nothing waits for it any more.
    assert "`reconciliation`" not in message


# --- gates ----------------------------------------------------------------------------------------

GATED = {
    "analyzed": ("extracted", "G1"),
    "ingestion_ready": ("analyzed", "G2"),
    "specified": ("ingestion_ready", "G2"),
    "verified": ("implemented", "G3"),
    "approved": ("uat", "G4"),
    "cut_over": ("shadow", "G5"),
    "retired": ("cut_over", "G6"),
    "retire_without_migration": ("analyzed", "G6"),
}


# `ingestion_ready` is part of G2 but has no record of its own (Q-048).
RECORDED = {to: value for to, value in GATED.items() if to != "ingestion_ready"}


@pytest.mark.parametrize("to", RECORDED)
def test_gate_is_refused_until_signoff_exists(
    project: Path, to: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The example has sign-off files. They count only when something verifies them."""
    for name in ("GITHUB_API_URL", "GITHUB_REPOSITORY", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)  # never ask a real forge
    start, gate = RECORDED[to]
    put_at_state(project, start)
    assert gate in refused(project, to)


def test_ingestion_ready_is_blocked_by_its_criteria_not_by_a_record(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q-048: a human enters it; the G2 record, needed for `specified`, covers it."""
    for name in ("GITHUB_API_URL", "GITHUB_REPOSITORY", "GITHUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    put_at_state(project, "analyzed")
    (project / "migrations/RET-001-monthly-net-revenue/signoffs/G2.yaml").unlink()
    message = refused(project, "ingestion_ready")
    assert "harness verify RET-001" in message, "the evidence of the example is of other files"
    assert "is solved" not in message
    assert "G2" not in message
    assert "sign-off" not in message.lower()


@pytest.mark.parametrize("to", ["analyzed", "specified", "retire_without_migration"])
def test_reason_of_the_gate_is_shown(project: Path, to: str) -> None:
    put_at_state(project, GATED[to][0])
    assert "evidence hash changed" in refused(project, to, gates=Gates("evidence hash changed"))


@pytest.mark.parametrize("to", GATED)
@pytest.mark.parametrize("agent", [AGENT, "agent:other-vendor"])
def test_agent_never_passes_a_gate(project: Path, to: str, agent: str) -> None:
    """Even with a valid sign-off a human makes the change."""
    put_at_state(project, GATED[to][0])
    assert "agent" in refused(project, to, by=agent, gates=Gates()).lower()


def test_retire_without_migration_with_a_valid_gate(project: Path) -> None:
    put_at_state(project, "extracted")
    gates = Gates()
    previous = move(project, "retire_without_migration", note="nobody uses it", gates=gates)
    assert previous == "extracted"
    assert set(gates.asked) == {(MANIFEST, "G6")}
    assert read(project)["status"] == "retire_without_migration"


# --- back, blocked and the end states -------------------------------------------------------------


@pytest.mark.parametrize("to", ["inventoried", "extracted", "analyzed", "specified", "uat"])
def test_human_moves_back_with_a_reason(project: Path, to: str) -> None:
    assert move(project, to, note="tolerance was wrong") == "approved"
    data = read(project)
    assert data["status"] == to
    assert len(data["history"]) == 10, "the old history stays"
    entry = data["history"][-1]
    assert entry["from"] == "approved"
    assert entry["note"] == "tolerance was wrong"
    # Only a gate records a hash. Otherwise going back would approve a changed oracle.
    assert entry.get("oracle_hash") is None


@pytest.mark.parametrize("note", [None, "", "  \n"])
@pytest.mark.parametrize("to", ["implemented", "blocked"])
def test_reason_is_required(project: Path, to: str, note: str | None) -> None:
    assert "note" in refused(project, to, note=note).lower()


def test_agent_never_moves_back(project: Path) -> None:
    assert "human" in refused(project, "implemented", by=AGENT, gates=Gates()).lower()


@pytest.mark.parametrize("state", ["inventoried", "implemented", "approved"])
def test_any_state_can_be_blocked(project: Path, state: str) -> None:
    put_at_state(project, state)
    assert move(project, "blocked", by=AGENT, note="no access to the source") == state
    assert read(project)["status"] == "blocked"


def test_blocked_returns_to_the_state_before_it(project: Path) -> None:
    put_at_state(project, "extracted")
    move(project, "blocked", note="waiting")
    assert move(project, "extracted", note="access granted") == "blocked"
    states = [entry["to"] for entry in read(project)["history"]]
    assert states == ["inventoried", "extracted", "blocked", "extracted"]


def test_agent_does_not_return_to_a_gated_state(project: Path) -> None:
    """SPEC 9: an agent never performs a gated transition. A human needs no new sign-off."""
    move(project, "blocked", note="stop this migration")
    assert "G4" in refused(project, "approved", by=AGENT)
    move(project, "approved")
    assert read(project)["status"] == "approved"


def test_blocked_returns_to_an_earlier_state_with_a_note(project: Path) -> None:
    put_at_state(project, "implemented")
    move(project, "blocked", note="waiting")
    refused(project, "extracted", note=None)
    refused(project, "extracted", by=AGENT)
    move(project, "extracted", note="the view changed")
    assert read(project)["status"] == "extracted"


def test_blocked_is_no_way_around_the_order(project: Path) -> None:
    put_at_state(project, "inventoried")
    move(project, "blocked", note="waiting")
    for to in ("extracted", "analyzed", "approved", "blocked"):
        refused(project, to, gates=Gates())


@pytest.mark.parametrize("end", ["retired", "retire_without_migration"])
def test_nothing_leaves_an_end_state(project: Path, end: str) -> None:
    if end == "retired":
        put_at_state(project, end)
    else:
        append_history(project, end)
    others = {"inventoried", "approved", "cut_over", "blocked", "retired"}
    for to in sorted(others | {"retire_without_migration"}):
        refused(project, to, gates=Gates())


@pytest.mark.parametrize(
    ("file", "detour"),
    [(LEGACY, ["analyzed"]), (TARGET, ["specified"]), (TARGET, ["blocked", "approved"])],
)
def test_changed_oracle_is_not_approved_by_moving_around(
    project: Path, file: str, detour: list[str]
) -> None:
    """Only a gate approves a new oracle, not a step back and not the end of a block."""
    (project / file).write_bytes((project / file).read_bytes() + b"# quietly changed\n")
    for to in detour:
        try:
            move(project, to, note="detour")
        except CheckFailedError:
            break
    assert [f for f in lint(project).findings if f.rule == "V2/oracle"]


@pytest.mark.parametrize("file", [LEGACY, LEGACY_SQL])
def test_next_gate_does_not_approve_a_changed_oracle(project: Path, file: str) -> None:
    """Entering `specified` records a new hash, which would hide the change."""
    put_at_state(project, "ingestion_ready")
    (project / file).write_bytes((project / file).read_bytes() + b"\n")
    assert "analyzed" in refused(project, "specified", gates=Gates())


def test_extracted_needs_the_definition_that_was_extracted(project: Path) -> None:
    put_at_state(project, "inventoried")
    (project / LEGACY_SQL).write_bytes((project / LEGACY_SQL).read_bytes() + b"-- changed\n")
    assert "bundle.yaml" in refused(project, "extracted")


def test_analyzed_needs_an_oracle_inside_legacy(project: Path) -> None:
    put_at_state(project, "extracted")
    replace_once(project / MANIFEST, "emulation: null", f"emulation: ../../{MART_SQL}")
    assert "not a protected file" in refused(project, "analyzed", gates=Gates())


# --- wrong usage ----------------------------------------------------------------------------------


@pytest.mark.parametrize("to", ["done", "", "Extracted", "extracted\nstatus: approved"])
def test_unknown_state_is_a_usage_error(project: Path, to: str) -> None:
    refused(project, to, error=ConfigError)


@pytest.mark.parametrize("name", ["RET-999", "", "../RET-001"])
def test_unknown_migration_is_a_usage_error(project: Path, name: str) -> None:
    before = (project / MANIFEST).read_bytes()
    with pytest.raises(ConfigError):
        set_state(project, name, "blocked", by=HUMAN, note="x", now=NOW)
    assert (project / MANIFEST).read_bytes() == before


@pytest.mark.parametrize("by", ["", "  "])
def test_change_needs_a_name(project: Path, by: str) -> None:
    """An empty `by` would make the manifest invalid."""
    refused(project, "blocked", by=by, error=HarnessError)


def test_broken_manifest_is_refused(project: Path) -> None:
    replace_once(project / MANIFEST, "reviewers: [", "reviewers: [[")
    refused(project, "blocked", error=HarnessError)
