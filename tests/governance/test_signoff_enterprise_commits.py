"""Profile `enterprise`: an approval approves only what the commit its review saw holds (Q-047).

The last `APPROVED` review of the approver on the record's pull request names a commit. At that
commit the record is the same request (`requested_at`) and every evidence file hashes to what
the approval says. Otherwise an old approval, for example on a merged pull request, would
approve evidence that changed after the review. Every approval also lists every file of the
gate's evidence as it is now, so a changed file cannot be dropped from the record. Checked by
the verdict (`signoff status`, `state set`) and by `harness guard --base main` with the forge
mocked on 127.0.0.1.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    ANALYSIS,
    PEOPLE,
    SIGNOFFS,
    TEAMS,
    MockGitHub,
    append,
    build_enterprise_base,
    commit,
    copy_repo,
    git,
    guard_errors,
    harness,
    head,
    manifest,
    mock_github,
    record,
    rewrite_record,
)

from git_repo import MANIFEST, append_history, isolate

PR = 7
AUTHOR = "author-h"
OWNER = "retail-lead-a"
SME = "retail-sme-c"
G1 = f"{SIGNOFFS}/G1.yaml"
SEEN = "which the review saw"
UNCOVERED = "did not approve evidence the gate needs"
EXTRA = ("--evidence", "waves/wave-1.yaml")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Path:
    return build_enterprise_base(examples, tmp_path_factory.mktemp("commits") / "base")


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "project")


@pytest.fixture
def mock() -> Iterator[MockGitHub]:
    with mock_github() as server:
        server.teams.update({team: list(members) for team, members in TEAMS.items()})
        server.pull(PR, AUTHOR)
        yield server


def run(root: Path, mock: MockGitHub, *args: str, code: int = 0) -> Any:
    return harness(root, *args, code=code, env=mock.env())


def request(root: Path, mock: MockGitHub, *more: str) -> str:
    """Request G1 and commit the draft that the reviewers see; return that commit."""
    run(root, mock, "signoff", "request", "RET-001", "G1", "--by", PEOPLE[AUTHOR], *more)
    commit(root, None, "signoff request: RET-001 G1")
    mock.head = head(root)
    return mock.head


def decide(root: Path, mock: MockGitHub, role: str, login: str, *more: str) -> None:
    args = ("--role", role, "--decision", "approve", "--by", PEOPLE[login], "--pr", str(PR), *more)
    run(root, mock, "signoff", "record", "RET-001", "G1", *args)


def g1(root: Path, mock: MockGitHub) -> str:
    """Record G1 by a data owner and an SME who approved the draft; return the draft commit."""
    draft = request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    return draft


def g1_status(root: Path, mock: MockGitHub) -> dict[str, Any]:
    (row,) = run(root, mock, "signoff", "status", "RET-001").data["migrations"]
    found: dict[str, Any] = {item["gate"]: item for item in row["signoffs"]}["G1"]
    return found


def problems(root: Path, mock: MockGitHub) -> str:
    item = g1_status(root, mock)
    assert item["valid"] is False, item
    return "\n".join(item["problems"])


def enter(root: Path, mock: MockGitHub, code: int = 0) -> str:
    args = ("state", "set", "RET-001", "analyzed", "--by", PEOPLE[OWNER])
    return str(run(root, mock, *args, code=code).message)


def digest(root: Path, path: str) -> str:
    return hashlib.sha256((root / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def rehash(root: Path, path: str) -> None:
    """Rewrite the record's hashes of `path` to the file as it is now; keep everything else."""
    new = digest(root, path)

    def change(data: Any) -> None:
        data["status"] = "approved"
        for item in data["approvals"]:
            for evidence in item["evidence"]:
                if evidence["path"] == path:
                    evidence["sha256"] = new

    rewrite_record(root, "G1", change)


def drop(root: Path, path: str) -> None:
    """Remove `path` from every approval's evidence list; keep the other files and hashes."""

    def change(data: Any) -> None:
        data["status"] = "approved"
        for item in data["approvals"]:
            item["evidence"] = [e for e in item["evidence"] if e["path"] != path]

    rewrite_record(root, "G1", change)


def merge(mock: MockGitHub, number: int = PR) -> None:
    mock.pulls[number].update(state="closed", merged=True, merged_at="2026-12-21T12:00:00Z")


# --- the reviewer's scenario: an old, merged pull request approves new evidence -------------------


def test_rehashed_record_with_the_old_approvals_does_not_count(
    root: Path, mock: MockGitHub
) -> None:
    """G1 approved on merged PR 7; the branch changes the analysis and rewrites the hashes."""
    draft = g1(root, mock)
    assert ANALYSIS in {e["path"] for e in record(root, "G1")["approvals"][0]["evidence"]}
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    merge(mock)
    approved = record(root, "G1")

    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    assert manifest(root)["status"] == "extracted"
    rehash(root, ANALYSIS)
    now = record(root, "G1")
    assert now["requested_at"] == approved["requested_at"]
    assert [a["forge_approval"] for a in now["approvals"]] == [
        a["forge_approval"] for a in approved["approvals"]
    ]
    assert {a["forge_approval"]["pr"] for a in now["approvals"]} == {PR}

    found = problems(root, mock)
    assert ANALYSIS in found
    assert draft[:12] in found
    assert SEEN in found
    assert ANALYSIS in enter(root, mock, code=1)


def test_the_guard_refuses_the_rehashed_record_with_the_old_approvals(
    root: Path, mock: MockGitHub
) -> None:
    """The same scenario through `harness guard --base main` with the mocked forge."""
    git(root, "checkout", "-q", "-b", "work")
    g1(root, mock)
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    # The control: the branch passes G1 with a record that counts.
    assert guard_errors(root, mock.env()) == {}
    git(root, "branch", "-f", "main", "HEAD")
    merge(mock)

    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    rehash(root, ANALYSIS)
    enter(root, mock, code=1)
    append_history(root, "analyzed")  # what `state set` refused, written by hand
    commit(root, None, "analysis, rehashed record, analyzed")
    found = guard_errors(root, mock.env())
    assert ("SGN-001", G1) in found
    message = " ".join(found[("SGN-001", G1)])
    assert ANALYSIS in message
    assert SEEN in message


# --- the same scenario, but the changed file is dropped from the approvals instead of rehashed ----


def test_old_approvals_without_the_changed_evidence_do_not_count(
    root: Path, mock: MockGitHub
) -> None:
    """Every approval must cover the gate's evidence as it is now; none may leave a file out."""
    g1(root, mock)
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    merge(mock)
    kept = {e["path"] for e in record(root, "G1")["approvals"][0]["evidence"]} - {ANALYSIS}

    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    drop(root, ANALYSIS)
    for item in record(root, "G1")["approvals"]:
        assert {e["path"] for e in item["evidence"]} == kept
        assert item["forge_approval"]["pr"] == PR

    found = problems(root, mock)
    lines = [line for line in found.splitlines() if UNCOVERED in line]
    assert len(lines) == 2, found
    for login, role in ((OWNER, "data_owner"), (SME, "sme")):
        (line,) = [line for line in lines if PEOPLE[login] in line]
        assert f"({role})" in line
        assert line.endswith(f": {ANALYSIS}.")
    message = enter(root, mock, code=1)
    assert ANALYSIS in message
    assert manifest(root)["status"] == "extracted"


def test_the_guard_refuses_old_approvals_without_the_changed_evidence(
    root: Path, mock: MockGitHub
) -> None:
    """The same scenario through `harness guard --base main` with the mocked forge."""
    git(root, "checkout", "-q", "-b", "work")
    g1(root, mock)
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    assert guard_errors(root, mock.env()) == {}
    git(root, "branch", "-f", "main", "HEAD")
    merge(mock)

    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    drop(root, ANALYSIS)
    enter(root, mock, code=1)
    append_history(root, "analyzed")  # what `state set` refused, written by hand
    commit(root, None, "analysis, record without it, analyzed")
    found = guard_errors(root, mock.env())
    assert ("SGN-001", G1) in found, found
    message = " ".join(found[("SGN-001", G1)])
    assert ANALYSIS in message
    assert UNCOVERED in message


# --- ... or deleted as well: the evidence is what the commit the review saw holds -----------------


def delete_after_merge(root: Path, mock: MockGitHub) -> str:
    """G1 on merged PR 7; then the analysis changes, is deleted and dropped from the approvals."""
    draft = g1(root, mock)
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    merge(mock)
    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    (root / ANALYSIS).unlink()
    drop(root, ANALYSIS)
    return draft


def test_old_approvals_without_the_deleted_evidence_do_not_count(
    root: Path, mock: MockGitHub
) -> None:
    """A deleted file is no evidence now, but the review saw it: the approvals must cover it."""
    draft = delete_after_merge(root, mock)
    for item in record(root, "G1")["approvals"]:
        assert ANALYSIS not in {e["path"] for e in item["evidence"]}
    found = problems(root, mock)
    said = (
        f"at commit {draft[:12]}, which the review saw, the gate's evidence also held "
        f"{ANALYSIS}, which the approval leaves out."
    )
    lines = [line for line in found.splitlines() if said in line]
    assert len(lines) == 2, found
    for login, role in ((OWNER, "data_owner"), (SME, "sme")):
        (line,) = [line for line in lines if PEOPLE[login] in line]
        assert f"({role})" in line
    assert ANALYSIS in enter(root, mock, code=1)
    assert manifest(root)["status"] == "extracted"


def test_the_guard_refuses_old_approvals_without_the_deleted_evidence(
    root: Path, mock: MockGitHub
) -> None:
    """The same scenario through `harness guard --base main` with the mocked forge."""
    git(root, "checkout", "-q", "-b", "work")
    g1(root, mock)
    enter(root, mock)
    commit(root, None, "RET-001 analyzed")
    assert guard_errors(root, mock.env()) == {}
    git(root, "branch", "-f", "main", "HEAD")
    merge(mock)

    append(root, ANALYSIS, "\nA claim that nobody reviewed.\n")
    run(root, mock, "signoff", "check", "--apply", "--by", PEOPLE[AUTHOR])
    (root / ANALYSIS).unlink()
    drop(root, ANALYSIS)
    enter(root, mock, code=1)
    append_history(root, "analyzed")  # what `state set` refused, written by hand
    commit(root, None, "analysis deleted, record without it, analyzed")
    found = guard_errors(root, mock.env())
    assert ("SGN-001", G1) in found, found
    message = " ".join(found[("SGN-001", G1)])
    assert ANALYSIS in message
    assert "which the approval leaves out" in message


def test_evidence_added_after_the_review_needs_a_new_review(root: Path, mock: MockGitHub) -> None:
    """The control: a file absent at the review commit, evidence now, was not seen by the review.

    The check of the reviewed commit's evidence does not excuse it; a review of the new commit
    makes the record count.
    """
    text = (root / ANALYSIS).read_bytes()
    (root / ANALYSIS).unlink()
    commit(root, None, "no analysis yet")
    draft = request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    (root / ANALYSIS).write_bytes(text)
    commit(root, None, "analysis")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    for item in record(root, "G1")["approvals"]:
        assert ANALYSIS in {e["path"] for e in item["evidence"]}

    found = problems(root, mock)
    lines = [line for line in found.splitlines() if ANALYSIS in line and draft[:12] in line]
    assert {login for login in (OWNER, SME) if any(PEOPLE[login] in x for x in lines)} == {
        OWNER,
        SME,
    }
    assert all(SEEN in line for line in lines)
    enter(root, mock, code=1)

    mock.head = head(root)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)


def test_a_review_of_a_commit_with_an_unreadable_migration_does_not_count(
    root: Path, mock: MockGitHub
) -> None:
    """Without the migration at the reviewed commit, the evidence the review saw is unknown."""
    request(root, mock)
    path = root / MANIFEST
    good = path.read_bytes()
    path.write_text("id: [RET-001\n", encoding="utf-8")
    commit(root, None, "broken migration")
    seen = mock.head = head(root)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    path.write_bytes(good)
    commit(root, None, "migration repaired")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    found = problems(root, mock)
    said = f"the migration cannot be read at commit {seen[:12]}, which was reviewed."
    assert sum(said in line for line in found.splitlines()) == 2, found
    enter(root, mock, code=1)


def test_extra_evidence_approved_on_the_forge_counts(root: Path, mock: MockGitHub) -> None:
    """The control: evidence beyond the gate's own (`request` and `record --evidence`) is fine."""
    request(root, mock, *EXTRA)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    decide(root, mock, "data_owner", OWNER, *EXTRA)
    decide(root, mock, "sme", SME)
    for item in record(root, "G1")["approvals"]:
        assert "waves/wave-1.yaml" in {e["path"] for e in item["evidence"]}
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)


# --- evidence changed after the review ------------------------------------------------------------


def test_evidence_pushed_after_the_approval_does_not_count(root: Path, mock: MockGitHub) -> None:
    """The reviewers approved the draft; the author pushed more analysis, then recorded."""
    draft = request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    append(root, ANALYSIS, "\nA paragraph pushed after the approvals.\n")
    commit(root, None, "more analysis")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    found = problems(root, mock)
    assert ANALYSIS in found
    assert draft[:12] in found
    assert PEOPLE[OWNER] in found and PEOPLE[SME] in found
    enter(root, mock, code=1)


def test_evidence_pushed_after_the_approval_counts_once_approved_again(
    root: Path, mock: MockGitHub
) -> None:
    """The control: both reviewers approve the commit with the new analysis."""
    request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    append(root, ANALYSIS, "\nA paragraph pushed after the approvals.\n")
    commit(root, None, "more analysis")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    mock.head = head(root)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)


@pytest.mark.parametrize(
    ("first", "last", "valid"),
    [("draft", "a" * 40, False), ("a" * 40, "draft", True)],
    ids=["good-then-unknown", "unknown-then-good"],
)
def test_the_last_approved_review_names_the_commit(
    root: Path, mock: MockGitHub, first: str, last: str, valid: bool
) -> None:
    draft = request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    for seen in (first, last):
        mock.review(PR, SME, "APPROVED", commit=draft if seen == "draft" else seen)
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    assert g1_status(root, mock)["valid"] is valid
    enter(root, mock, code=0 if valid else 1)


def test_line_endings_do_not_change_what_was_approved(root: Path, mock: MockGitHub) -> None:
    """Hashes are of LF text: the commit may hold CRLF where the working tree has LF."""
    path = root / ANALYSIS
    text = path.read_bytes().replace(b"\r\n", b"\n")
    path.write_bytes(text.replace(b"\n", b"\r\n"))
    request(root, mock)
    path.write_bytes(text)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    assert g1_status(root, mock)["valid"] is True


# --- the commit the review names ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("seen", "says"),
    [
        ("a" * 40, "is not in this repository"),
        ("0" * 64, "is not in this repository"),
        ("", "names no commit"),
        ("F" * 40, "names no commit"),
        ("abc1234", "names no commit"),
        ("g" * 40, "names no commit"),
    ],
    ids=["unknown-sha1", "unknown-sha256", "empty", "upper-case", "short", "not-hex"],
)
def test_a_review_of_no_known_commit_does_not_count(
    root: Path, mock: MockGitHub, seen: str, says: str
) -> None:
    request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    mock.review(PR, SME, "APPROVED", commit=seen)
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    found = problems(root, mock)
    assert says in found
    line = next(p for p in found.splitlines() if says in p)
    assert PEOPLE[SME] in line and f"#{PR}" in line
    assert PEOPLE[OWNER] not in found
    enter(root, mock, code=1)


def test_a_review_of_a_commit_without_the_record_does_not_count(
    root: Path, mock: MockGitHub
) -> None:
    """The reviewers saw the commit before the request: no record there."""
    before = head(root)
    request(root, mock)
    mock.review(PR, OWNER, "APPROVED", commit=before)
    mock.review(PR, SME, "APPROVED")
    decide(root, mock, "data_owner", OWNER)
    decide(root, mock, "sme", SME)
    found = problems(root, mock)
    assert before[:12] in found
    assert G1 in found
    assert PEOPLE[OWNER] in found
    assert PEOPLE[SME] not in found
    enter(root, mock, code=1)


def test_another_request_at_the_review_commit_does_not_count(root: Path, mock: MockGitHub) -> None:
    """The record's `requested_at` is not the one of the draft the reviewers saw."""
    g1(root, mock)
    assert g1_status(root, mock)["valid"] is True
    rewrite_record(root, "G1", lambda data: data.update(requested_at="2026-12-01T09:00:00Z"))
    found = problems(root, mock)
    assert "not the same request" in found
    assert PEOPLE[OWNER] in found and PEOPLE[SME] in found
    enter(root, mock, code=1)


def test_a_second_approver_who_reviewed_a_later_commit_counts(root: Path, mock: MockGitHub) -> None:
    """The SME reviewed after the data owner's approval was committed: same request, evidence."""
    request(root, mock)
    mock.review(PR, OWNER, "APPROVED")
    decide(root, mock, "data_owner", OWNER)
    commit(root, None, "signoff: data owner approved")
    mock.head = head(root)
    mock.review(PR, SME, "APPROVED")
    decide(root, mock, "sme", SME)
    seen = [review["commit_id"] for review in mock.reviews[PR]]
    assert len(set(seen)) == 2
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)
