"""The CI guard on a changed record of a gate the base passed, in `solo` (SPEC 16.4, 27.2).

The base passed G1 with `approve_with_conditions` and one open condition. On the branch the
record may only close conditions (`closed_at` from null to a time, and the stored `status`), and
the record must still count: its last commit is signed by a key the base trusts. Anything else
is SGN-001 from `harness guard --base main`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    SIGNOFFS,
    SOLO_EMAIL,
    build_solo_base,
    commit,
    copy_repo,
    git,
    guard_errors,
    harness,
    make_key,
    record,
    rewrite_record,
)

from git_repo import isolate

G1 = f"{SIGNOFFS}/G1.yaml"
CLOSES_ONLY = "may only close conditions"
CLOSED = "2026-12-22T08:00:00Z"


class Keys:
    """The sign-off key that the base trusts, and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


def record_g1_with_a_condition(root: Path) -> None:
    harness(root, "signoff", "request", "RET-001", "G1", "--by", SOLO_EMAIL)
    harness(
        root,
        *("signoff", "record", "RET-001", "G1", "--role", "data_owner"),
        *("--decision", "approve_with_conditions"),
        *("--condition", "Explain the rounding of refunds|2027-01-31", "--by", SOLO_EMAIL),
    )
    harness(
        root,
        *("signoff", "record", "RET-001", "G1", "--role", "sme", "--decision", "approve"),
        *("--by", SOLO_EMAIL),
    )


@pytest.fixture(scope="module")
def open_base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    """`main` passed G1 (`analyzed`) with condition G1-C1 open, signed by the trusted key."""
    root = build_solo_base(examples, tmp_path_factory.mktemp("open") / "base", keys.signoff)
    record_g1_with_a_condition(root)
    commit(root, keys.signoff, "signoff: RET-001 G1")
    harness(root, "state", "set", "RET-001", "analyzed", "--by", SOLO_EMAIL)
    commit(root, None, "RET-001 analyzed")
    git(root, "branch", "-f", "main", "HEAD")
    return root


@pytest.fixture(scope="module")
def closed_base(open_base: Path, tmp_path_factory: pytest.TempPathFactory, keys: Keys) -> Path:
    """`main` as `open_base`, then G1-C1 closed by its approver in a trusted commit."""
    root = copy_repo(open_base, tmp_path_factory.mktemp("closed") / "base")
    harness(root, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)
    commit(root, keys.signoff, "signoff: close G1-C1")
    git(root, "branch", "-f", "main", "HEAD")
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def branch(open_base: Path, tmp_path: Path) -> Path:
    return copy_repo(open_base, tmp_path / "branch")


@pytest.fixture
def closed(closed_base: Path, tmp_path: Path) -> Path:
    return copy_repo(closed_base, tmp_path / "closed")


def condition(root: Path) -> dict[str, Any]:
    found: dict[str, Any] = record(root, "G1")["approvals"][0]["conditions"][0]
    return found


def close_by_hand(data: Any) -> None:
    data["approvals"][0]["conditions"][0]["closed_at"] = CLOSED


def close_with_the_command(root: Path) -> None:
    harness(root, "signoff", "close", "RET-001", "G1", "G1-C1", "--by", SOLO_EMAIL)


def g1_messages(root: Path) -> str:
    found = guard_errors(root)
    assert ("SGN-001", G1) in found, found
    return " ".join(found[("SGN-001", G1)])


def test_the_base_passed_g1_with_an_open_condition(open_base: Path) -> None:
    """The fixture is what the tests below assume."""
    data = record(open_base, "G1")
    assert data["approvals"][0]["decision"] == "approve_with_conditions"
    assert condition(open_base)["id"] == "G1-C1"
    assert condition(open_base)["closed_at"] is None
    assert guard_errors(open_base) == {}


# --- (i) and (ii): unsigned edits -----------------------------------------------------------------


@pytest.mark.parametrize("how", ["command", "by-hand"])
def test_an_unsigned_closure_of_a_condition_does_not_count(branch: Path, how: str) -> None:
    if how == "command":
        close_with_the_command(branch)
    else:
        rewrite_record(branch, "G1", close_by_hand)
    assert condition(branch)["closed_at"] is not None
    commit(branch, None, "close G1-C1, unsigned")
    message = g1_messages(branch)
    assert CLOSES_ONLY not in message  # a closure is allowed; the signature is missing


def test_an_unsigned_change_to_a_plain_approval_does_not_count(branch: Path) -> None:
    """Dropping the condition and turning the decision into `approve`, without a signature."""

    def drop(data: Any) -> None:
        data["approvals"][0]["decision"] = "approve"
        data["approvals"][0]["conditions"] = []

    rewrite_record(branch, "G1", drop)
    commit(branch, None, "no more conditions, unsigned")
    assert CLOSES_ONLY in g1_messages(branch)


# --- (iii): the right way -------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["command", "by-hand"])
def test_a_closure_signed_by_the_trusted_key_passes(branch: Path, keys: Keys, how: str) -> None:
    if how == "command":
        close_with_the_command(branch)
    else:
        rewrite_record(branch, "G1", close_by_hand)
    commit(branch, keys.signoff, "signoff: close G1-C1")
    assert guard_errors(branch) == {}


def test_a_closure_signed_by_another_key_does_not_count(branch: Path, keys: Keys) -> None:
    close_with_the_command(branch)
    commit(branch, keys.other, "close G1-C1")
    message = g1_messages(branch)
    assert CLOSES_ONLY not in message


# --- (iv): a signed commit changes more than closures --------------------------------------------


def comment(data: Any) -> None:
    data["approvals"][1]["comment"] = "Reviewed again."


def evidence_hash(data: Any) -> None:
    data["approvals"][0]["evidence"][0]["sha256"] = "0" * 64


def condition_text(data: Any) -> None:
    data["approvals"][0]["conditions"][0]["text"] = "Something easier."


def condition_due(data: Any) -> None:
    data["approvals"][0]["conditions"][0]["due"] = "2027-12-31"


def approval_time(data: Any) -> None:
    data["approvals"][1]["at"] = "2026-12-20T08:00:00Z"


def decision(data: Any) -> None:
    data["approvals"][0]["decision"] = "approve"
    data["approvals"][0]["conditions"] = []


def close_and_comment(data: Any) -> None:
    close_by_hand(data)
    comment(data)


@pytest.mark.parametrize(
    "change",
    [
        comment,
        evidence_hash,
        condition_text,
        condition_due,
        approval_time,
        decision,
        close_and_comment,
    ],
    ids=lambda change: change.__name__,
)
def test_a_signed_change_beyond_closing_conditions_is_refused(
    branch: Path, keys: Keys, change: Any
) -> None:
    rewrite_record(branch, "G1", change)
    commit(branch, keys.signoff, "signoff: G1 edited")
    assert CLOSES_ONLY in g1_messages(branch)


# --- (v): reopening a closed condition -----------------------------------------------------------


def test_the_closed_base_passes(closed: Path) -> None:
    assert condition(closed)["closed_at"] is not None
    assert guard_errors(closed) == {}


@pytest.mark.parametrize("closed_at", [None, "2026-12-23T08:00:00Z"], ids=["reopened", "moved"])
def test_a_closed_condition_cannot_be_reopened_or_moved(
    closed: Path, keys: Keys, closed_at: str | None
) -> None:
    assert condition(closed)["closed_at"] != closed_at

    def reopen(data: Any) -> None:
        data["approvals"][0]["conditions"][0]["closed_at"] = closed_at

    rewrite_record(closed, "G1", reopen)
    commit(closed, keys.signoff, "signoff: G1-C1 again")
    assert CLOSES_ONLY in g1_messages(closed)
