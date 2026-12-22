"""Profile `solo`: a merge must not bring back an older signed record.

`git log -1 -- <record>` follows the parent of a merge whose file matches the merge, so after a
merge that takes the record from a side branch it names an old signed commit. A later signed
decision on the main line (for example a `reject`) would then be undone by an unsigned merge.
`changed_outside` lists commits of HEAD's history, merges left out, that changed the record and
do not come before the signed commit; `solo` refuses the record while there are any. The normal
flow, a record signed on a branch and merged with a merge commit, still counts.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from signoff_support import (
    SOLO_EMAIL,
    append,
    build_solo_base,
    commit,
    copy_repo,
    git,
    guard_errors,
    harness,
    head,
    make_key,
    record,
    statuses,
)

from git_repo import FOLDER, append_history, isolate
from harness.core.git import changed_outside

G1 = f"{FOLDER}/signoffs/G1.yaml"
BROUGHT_BACK = "a merge brought back an older record"
SIDE_FILE = "waves/wave-1.yaml"


@pytest.fixture(scope="module")
def key(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_key(tmp_path_factory.mktemp("keys"), "signoff")


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, key: Path) -> Path:
    return build_solo_base(examples, tmp_path_factory.mktemp("merges") / "base", key)


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


def decide(root: Path, role: str, decision: str = "approve") -> None:
    args = ("--role", role, "--decision", decision, "--by", SOLO_EMAIL)
    harness(root, "signoff", "record", "RET-001", "G1", *args)


def approve_g1(root: Path) -> None:
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    decide(root, "data_owner")
    decide(root, "sme")


def move(root: Path, code: int = 0) -> str:
    args = ("state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    return str(harness(root, *args, code=code).message)


def side_change(root: Path, branch: str, start: str) -> None:
    """Make a side branch from `start` with one change that is no evidence of G1."""
    git(root, "checkout", "-q", "-b", branch, start)
    append(root, SIDE_FILE, "\n# A synthetic note from the side branch.\n")
    commit(root, None, "side work")
    git(root, "checkout", "-q", "work")


def merge_taking_the_record(root: Path, branch: str) -> None:
    """Merge `branch` with an unsigned merge commit that keeps the side's version of G1."""
    git(root, "merge", "-q", "--no-ff", "--no-commit", branch)
    git(root, "checkout", branch, "--", G1)
    commit(root, None, f"Merge branch '{branch}'")


# --- the reviewer's scenario ----------------------------------------------------------------------


def brought_back(root: Path, key: Path) -> tuple[str, str]:
    """S1 approves G1, S2 rejects it; a merge from a branch of S1 brings S1's record back."""
    approve_g1(root)
    commit(root, key, "signoff: RET-001 G1 approved")
    s1 = head(root)
    decide(root, "sme", "reject")
    assert record(root, "G1")["status"] == "rejected"
    commit(root, key, "signoff: RET-001 G1 rejected")
    s2 = head(root)
    side_change(root, "side", s1)
    merge_taking_the_record(root, "side")
    assert record(root, "G1")["status"] == "approved"
    side = git(root, "rev-parse", "side").strip()
    assert git(root, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:] == [s2, side]
    return s1, s2


def test_a_merge_that_brings_back_an_older_record_does_not_count(repo: Path, key: Path) -> None:
    s1, s2 = brought_back(repo, key)
    row = statuses(repo)["G1"]
    assert row["valid"] is False
    (problem,) = [p for p in row["problems"] if BROUGHT_BACK in p]
    assert s2[:12] in problem
    assert f"signed commit {s1[:12]}" in problem
    assert f"`{G1}`" in problem
    message = move(repo, code=1)
    assert BROUGHT_BACK in message


def test_the_guard_refuses_a_merge_that_brings_back_an_older_record(repo: Path, key: Path) -> None:
    """The base is the main line before the merge; the branch writes the history by hand."""
    _, s2 = brought_back(repo, key)
    git(repo, "branch", "-f", "main", s2)
    move(repo, code=1)
    append_history(repo, "analyzed")  # what `state set` refused, written by hand
    commit(repo, None, "RET-001 analyzed")
    found = guard_errors(repo)
    assert ("SGN-001", G1) in found, found
    assert BROUGHT_BACK in " ".join(found[("SGN-001", G1)])


# --- the control: a record signed on a branch and merged with a merge commit ----------------------


def signed_on_a_branch(root: Path, key: Path) -> None:
    """Sign G1 on a branch; the main line moves on; an unsigned `--no-ff` merge brings it in."""
    git(root, "checkout", "-q", "-b", "signoff-g1")
    approve_g1(root)
    commit(root, key, "signoff: RET-001 G1")
    git(root, "checkout", "-q", "work")
    append(root, SIDE_FILE, "\n# Other synthetic work on the main line.\n")
    commit(root, None, "other work")
    git(root, "branch", "-f", "main", "HEAD")
    git(root, "merge", "-q", "--no-ff", "--no-edit", "signoff-g1")


def test_a_record_merged_with_a_merge_commit_counts(repo: Path, key: Path) -> None:
    signed_on_a_branch(repo, key)
    assert statuses(repo)["G1"]["valid"] is True
    move(repo)


def test_the_guard_accepts_a_record_merged_with_a_merge_commit(repo: Path, key: Path) -> None:
    signed_on_a_branch(repo, key)
    move(repo)
    commit(repo, None, "RET-001 analyzed")
    assert guard_errors(repo) == {}


# --- `changed_outside` ----------------------------------------------------------------------------


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    """A Git repository with two files and no project in it."""
    root = tmp_path / "plain"
    root.mkdir()
    git(root, "init", "-q", "-b", "main", "--template=")
    return root


def change(root: Path, name: str, text: str) -> str:
    (root / name).write_text(text, encoding="utf-8")
    commit(root, None, f"{name}: {text}")
    return head(root)


def test_changed_outside_is_empty_for_history_that_ends_at_the_commit(plain: Path) -> None:
    change(plain, "rec", "one")
    last = change(plain, "rec", "two")
    assert changed_outside(plain, last, "rec") == []


def test_changed_outside_ignores_later_commits_of_other_files(plain: Path) -> None:
    last = change(plain, "rec", "one")
    change(plain, "other", "a")
    assert changed_outside(plain, last, "rec") == []


def test_changed_outside_lists_later_commits_of_the_file(plain: Path) -> None:
    first = change(plain, "rec", "one")
    second = change(plain, "rec", "two")
    change(plain, "other", "a")
    third = change(plain, "rec", "three")
    assert changed_outside(plain, first, "rec") == [third, second]


def test_changed_outside_ignores_a_merge_that_changes_nothing(plain: Path) -> None:
    last = change(plain, "rec", "one")
    git(plain, "checkout", "-q", "-b", "side")
    change(plain, "other", "side")
    git(plain, "checkout", "-q", "main")
    change(plain, "other2", "main")
    git(plain, "merge", "-q", "--no-ff", "--no-edit", "side")
    assert changed_outside(plain, last, "rec") == []


def test_changed_outside_ignores_the_merge_but_not_what_it_undid(plain: Path) -> None:
    """The plain-Git form of the scenario: the merge itself is left out, S2 is listed."""
    s1 = change(plain, "rec", "approved")
    s2 = change(plain, "rec", "rejected")
    git(plain, "checkout", "-q", "-b", "side", s1)
    change(plain, "other", "side")
    git(plain, "checkout", "-q", "main")
    git(plain, "merge", "-q", "--no-ff", "--no-commit", "side")
    git(plain, "checkout", "side", "--", "rec")
    commit(plain, None, "Merge branch 'side'")
    merge = head(plain)
    assert (plain / "rec").read_text(encoding="utf-8") == "approved"
    assert changed_outside(plain, s1, "rec") == [s2]
    assert merge not in changed_outside(plain, s1, "rec")
