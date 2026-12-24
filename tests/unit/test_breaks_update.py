"""Breaks: what a person or an agent may do with one, and what acceptance means (SPEC 25.4)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "conformance" / "recon"))
sys.path.insert(0, str(ROOT / "tests" / "governance"))

from breaks_support import ACCEPT, current, january, moment, opened, tiny_project, update  # noqa: E402
from recon_support import STORE  # noqa: E402
from signoff_support import AGENT, SOLO_EMAIL, Run, audit, harness  # noqa: E402


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tiny_project(tmp_path_factory.mktemp("breaks") / "base")


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


# --- what people may do ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args", [("--status", "closed"), ("--root-cause", "gremlins"), ()], ids=str
)
def test_a_wrong_update_is_a_usage_error(root: Path, args: tuple[str, ...]) -> None:
    name = opened(root)
    before = (root / STORE).read_bytes()
    update(root, name, *args, code=2)
    assert (root / STORE).read_bytes() == before


def refused(root: Path, name: str, *args: str, by: str = SOLO_EMAIL, **more: Any) -> str:
    """The update fails and leaves the store and the audit log as they were."""
    before, events = (root / STORE).read_bytes(), audit(root)
    run = harness(root, "breaks", "update", name, *args, "--by", by, code=1, **more)
    assert (root / STORE).read_bytes() == before
    assert audit(root) == events
    return run.message


def test_nobody_resolves_a_break_by_hand(root: Path) -> None:
    """Only a run that ties out does."""
    name = opened(root)
    assert "recon run" in refused(root, name, "--status", "resolved", "--resolution", "Fixed.")


def test_accepting_needs_a_role_and_a_resolution(root: Path) -> None:
    name = opened(root)
    before = (root / STORE).read_bytes()
    for args, word in (
        (("--status", "accepted", "--role", "data_owner"), "--resolution"),
        (("--status", "accepted", "--resolution", "Known."), "--role"),
        (("--status", "accepted", "--role", "data_owner", "--resolution", "  "), "--resolution"),
    ):
        result = harness_any(root, name, *args)
        assert result.code in (1, 2)
        assert word in result.message
        assert (root / STORE).read_bytes() == before


def harness_any(root: Path, name: str, *args: str) -> Run:
    """An update that fails, whether as a wrong use (2) or as a refused one (1)."""
    try:
        return update(root, name, *args, code=2)
    except AssertionError:
        return update(root, name, *args, code=1)


def test_a_role_that_the_matrix_does_not_name_cannot_accept(root: Path) -> None:
    """`accepted_difference: {all_of: [data_owner]}` in governance/approval_matrix.yaml."""
    name = opened(root)
    args = ("--status", "accepted", "--role", "sme", "--resolution", "Known.")
    message = refused(root, name, *args)
    assert "data_owner" in message


def test_somebody_who_does_not_hold_the_role_cannot_accept(root: Path) -> None:
    name = opened(root)
    message = refused(root, name, *ACCEPT, by="somebody.else@example.com")
    assert "somebody.else@example.com" in message


@pytest.mark.parametrize("by", ["agent:claude", SOLO_EMAIL])
def test_an_agent_never_accepts(root: Path, by: str) -> None:
    """Also when it gives the name of the owner."""
    name = opened(root)
    env = AGENT if by == SOLO_EMAIL else None
    assert "agent" in refused(root, name, *ACCEPT, by=by, env=env).lower()


def test_an_agent_may_say_what_it_found(root: Path) -> None:
    name = opened(root)
    args = ("--status", "explained", "--root-cause", "transformation_bug")
    update(root, name, *args, env=AGENT)
    found = current(root, name)
    assert (found["status"], found["root_cause"]) == ("explained", "transformation_bug")
    assert audit(root)[-1]["by"].startswith("agent:")


def test_the_owner_accepts_a_break(root: Path) -> None:
    name = opened(root)
    record = update(root, name, *ACCEPT).data["break"]
    shown = current(root, name)
    assert {key: shown[key] for key in record} == record
    assert (record["status"], record["resolution"]) == ("accepted", "Known. Synthetic.")
    (who,) = record["accepted_by"]
    assert (who["role"], who["principal"]) == ("data_owner", SOLO_EMAIL)
    assert moment(who["at"])


def test_an_agent_cannot_rewrite_the_reason_of_an_accepted_break(root: Path) -> None:
    """The record would keep the name of the owner under words that the owner never saw."""
    name = opened(root)
    update(root, name, *ACCEPT)
    refused(root, name, "--resolution", "Rewritten.", env=AGENT)
    assert current(root, name)["resolution"] == "Known. Synthetic."


def test_every_update_is_in_the_audit_log(root: Path) -> None:
    name = opened(root)
    before = len(audit(root))
    update(root, name, "--status", "investigating")
    update(root, name, *ACCEPT)
    first, second = audit(root)[before:]
    assert [first["event"], second["event"]] == ["break_updated", "break_accepted"]
    for event in (first, second):
        assert event["by"] == SOLO_EMAIL
        assert name in event.values(), event


# --- accepted is not green ------------------------------------------------------------------------


@pytest.mark.parametrize("off", [10, 4])
def test_an_accepted_break_stays_accepted_while_it_does_not_grow(root: Path, off: int) -> None:
    """The run is still red: `january` checks exit 1 for every difference."""
    name = opened(root, 10)
    update(root, name, *ACCEPT)
    assert january(root, off)["reopened"] == []
    record = current(root, name)
    assert record["status"] == "accepted"
    assert record["accepted_by"]


@pytest.mark.parametrize("off", [11, -11])
def test_an_accepted_break_opens_again_when_it_grows(root: Path, off: int) -> None:
    """Somebody accepted ten, not eleven, in whatever direction."""
    name = opened(root, 10)
    update(root, name, *ACCEPT)
    assert january(root, off)["reopened"] == [name]
    record = current(root, name)
    assert record["status"] == "open"
    assert record["accepted_by"] == [], "the old approval does not cover the new difference"


def test_an_accepted_break_that_came_back_needs_a_new_decision(root: Path) -> None:
    name = opened(root, 10)
    update(root, name, *ACCEPT)
    assert january(root, 0)["resolved"] == [name]
    assert january(root, 10)["reopened"] == [name]
    assert current(root, name)["status"] == "open"
