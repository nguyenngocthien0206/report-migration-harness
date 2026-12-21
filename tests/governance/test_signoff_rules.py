"""Pure rules of sign-offs (SPEC 26.2, 27.2): roles, status, separation of duties, break-glass.

These tests need no Git and no forge. Times are fixed.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from harness.core.artifacts.base import ApprovalRule
from harness.core.artifacts.governance import Signoff
from harness.core.governance.actions import parse_condition
from harness.core.governance.forge import ForgeReader, latest_decision
from harness.core.governance.judge import regression_target
from harness.core.governance.rules import (
    break_glass_problems,
    business_deadline,
    is_agent,
    needed,
    separation_problems,
    shared_approvers,
    status_of,
)
from harness.errors import ConfigError
from harness.interfaces import PullRequest, Review

EVIDENCE = [{"path": "migrations/RET-001-monthly-net-revenue/analysis.md", "sha256": "1" * 64}]
G1 = ApprovalRule(all_of=["data_owner", "sme"])
G2 = ApprovalRule(all_of=["data_owner", "platform_owner"], add_if_regulatory=["compliance"])
G3 = ApprovalRule(any_of=["migration_lead"])
# Friday 2026-12-18, 10:00 UTC. Two business days later is Tuesday 2026-12-22, 10:00 UTC.
FRIDAY = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)


def approval(
    role: str,
    principal: str,
    decision: str = "approve",
    at: str = "2026-12-18T10:00:00Z",
    conditions: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    if decision == "approve_with_conditions" and not conditions:
        conditions = [condition("G1-C1")]
    return {
        "role": role,
        "principal": principal,
        "at": at,
        "decision": decision,
        "conditions": list(conditions),
        "evidence": EVIDENCE,
    }


def condition(name: str, closed: str | None = None) -> dict[str, Any]:
    return {
        "id": name,
        "text": "Confirm the synthetic rule",
        "due": "2027-01-15",
        "closed_at": closed,
    }


def signoff(gate: str, *approvals: dict[str, Any], break_glass: bool = False) -> Signoff:
    return Signoff.model_validate(
        {
            "gate": gate,
            "migration": "RET-001",
            "governance_profile": "enterprise",
            "break_glass": break_glass,
            "requested_at": "2026-12-17T10:00:00Z",
            "approvals": list(approvals),
            "status": "pending",
        }
    )


# --- required roles -------------------------------------------------------------------------------


def test_all_of_needs_every_role() -> None:
    need = needed(G1, regulatory=False)
    assert need.missing(set()) == ["data_owner", "sme"]
    assert need.missing({"data_owner"}) == ["sme"]
    assert need.missing({"data_owner", "sme"}) == []


def test_regulatory_adds_compliance_only_when_regulatory() -> None:
    assert "compliance" not in needed(G2, regulatory=False).roles
    regulatory = needed(G2, regulatory=True)
    assert set(regulatory.roles) == {"data_owner", "platform_owner", "compliance"}
    assert regulatory.missing({"data_owner", "platform_owner"}) == ["compliance"]


def test_any_of_needs_one_of_the_roles() -> None:
    need = needed(ApprovalRule(any_of=["migration_lead", "platform_owner"]), regulatory=False)
    assert need.missing(set()) != []
    assert need.missing({"platform_owner"}) == []
    assert needed(G3, regulatory=False).missing({"migration_lead"}) == []


def test_g6_lite_needs_only_the_data_owner() -> None:
    """SPEC 9: `retire_without_migration` needs G6-lite by the data owner."""
    rule = ApprovalRule(all_of=["data_owner", "platform_owner"], add_if_regulatory=["compliance"])
    lite = needed(rule, regulatory=True, only=("data_owner",))
    assert lite.missing({"data_owner"}) == []
    assert lite.missing({"platform_owner"}) == ["data_owner"]


# --- status (SPEC 27.2): invalidated > rejected > pending > open conditions > approved ------------

OWNER = "owner.a@example.com"
SME = "sme.b@example.com"


@pytest.mark.parametrize(
    ("approvals", "changed", "expected"),
    [
        ([approval("data_owner", OWNER), approval("sme", SME)], [], "approved"),
        ([approval("data_owner", OWNER)], [], "pending"),
        ([], [], "pending"),
        (
            [approval("data_owner", OWNER), approval("sme", SME, "reject")],
            [],
            "rejected",
        ),
        ([approval("data_owner", OWNER, "reject")], [], "rejected"),
        (
            [approval("data_owner", OWNER, "approve_with_conditions"), approval("sme", SME)],
            [],
            "approved_with_open_conditions",
        ),
        (
            [
                approval(
                    "data_owner",
                    OWNER,
                    "approve_with_conditions",
                    conditions=[condition("G1-C1", "2026-12-20T00:00:00Z")],
                ),
                approval("sme", SME),
            ],
            [],
            "approved",
        ),
        (
            [approval("data_owner", OWNER), approval("sme", SME, "reject")],
            ["migrations/RET-001-monthly-net-revenue/analysis.md"],
            "invalidated",
        ),
        ([approval("data_owner", OWNER)], ["catalog/x.yaml"], "invalidated"),
    ],
    ids=[
        "every-role",
        "role-missing",
        "nobody",
        "one-reject",
        "reject-and-missing",
        "open-condition",
        "closed-condition",
        "changed-wins-over-reject",
        "changed-wins-over-pending",
    ],
)
def test_status_of_a_record(
    approvals: list[dict[str, Any]], changed: list[str], expected: str
) -> None:
    record = signoff("G1", *approvals)
    assert status_of(record, needed(G1, regulatory=False), changed) == expected


def test_a_reject_does_not_count_as_the_role() -> None:
    record = signoff("G1", approval("data_owner", OWNER, "reject"), approval("sme", SME))
    assert status_of(record, needed(G1, regulatory=False), []) == "rejected"


# --- agents (SGN-001) -----------------------------------------------------------------------------


@pytest.mark.parametrize("principal", ["agent:claude", "agent:other-vendor", " agent:x"])
def test_agent_principals_are_agents(principal: str) -> None:
    assert is_agent(principal)


@pytest.mark.parametrize("principal", ["agentur.lead@example.com", "solo.owner@example.com"])
def test_human_principals_are_not_agents(principal: str) -> None:
    assert not is_agent(principal)


# --- separation of duties (SGN-002) ---------------------------------------------------------------


def test_two_distinct_humans_who_did_not_write_the_change_pass() -> None:
    record = signoff("G1", approval("data_owner", OWNER), approval("sme", SME))
    found = separation_problems(
        record, authors={"author.c@example.com"}, min_humans=2, author_cannot_approve=True
    )
    assert found == []


def test_one_person_with_two_roles_is_one_human() -> None:
    record = signoff("G1", approval("data_owner", OWNER), approval("sme", OWNER))
    found = separation_problems(record, authors=set(), min_humans=2, author_cannot_approve=True)
    assert found
    assert all("SGN-002" in problem for problem in found)


def test_the_author_cannot_approve_and_does_not_count() -> None:
    record = signoff("G1", approval("data_owner", OWNER), approval("sme", SME))
    found = separation_problems(record, authors={OWNER}, min_humans=2, author_cannot_approve=True)
    assert any(OWNER in problem and "SGN-002" in problem for problem in found)
    assert len(found) == 2  # the author, and only one human left


def test_rejecting_humans_do_not_count_as_approvers() -> None:
    record = signoff("G1", approval("data_owner", OWNER), approval("sme", SME, "reject"))
    found = separation_problems(record, authors=set(), min_humans=2, author_cannot_approve=True)
    assert any("SGN-002" in problem for problem in found)


# --- break-glass (SGN-003) ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (datetime(2026, 12, 18, 10, 0, tzinfo=UTC), datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
        (datetime(2026, 12, 17, 10, 0, tzinfo=UTC), datetime(2026, 12, 21, 10, 0, tzinfo=UTC)),
        (datetime(2026, 12, 21, 10, 0, tzinfo=UTC), datetime(2026, 12, 23, 10, 0, tzinfo=UTC)),
        (datetime(2026, 12, 19, 10, 0, tzinfo=UTC), datetime(2026, 12, 22, 10, 0, tzinfo=UTC)),
    ],
    ids=["friday", "thursday", "monday", "saturday"],
)
def test_business_days_skip_the_weekend(start: datetime, expected: datetime) -> None:
    assert business_deadline(start, 2) == expected


BOARD = "board.chair@example.com"
URGENT = approval("governance_board", BOARD, at="2026-12-18T10:00:00Z")


def glass(*approvals: dict[str, Any]) -> Signoff:
    return signoff("G1", URGENT, *approvals, break_glass=True)


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 19, 12, 0, tzinfo=UTC),  # Saturday
        datetime(2026, 12, 21, 12, 0, tzinfo=UTC),  # Monday: a calendar count would be late
        datetime(2026, 12, 22, 9, 59, tzinfo=UTC),  # Tuesday, just before the deadline
    ],
)
def test_break_glass_alone_passes_in_time(now: datetime) -> None:
    found = break_glass_problems(
        glass(), needed(G1, regulatory=False), role="governance_board", days=2, now=now
    )
    assert found == []


def test_break_glass_alone_fails_after_two_business_days() -> None:
    now = datetime(2026, 12, 22, 10, 1, tzinfo=UTC)
    found = break_glass_problems(
        glass(), needed(G1, regulatory=False), role="governance_board", days=2, now=now
    )
    assert found
    assert all("SGN-003" in problem for problem in found)


def test_break_glass_reviewed_in_time_passes_later() -> None:
    record = glass(
        approval("data_owner", OWNER, at="2026-12-21T09:00:00Z"),
        approval("sme", SME, at="2026-12-22T09:00:00Z"),
    )
    now = datetime(2027, 1, 15, 12, 0, tzinfo=UTC)
    found = break_glass_problems(
        record, needed(G1, regulatory=False), role="governance_board", days=2, now=now
    )
    assert found == []


def test_break_glass_reviewed_too_late_fails() -> None:
    record = glass(
        approval("data_owner", OWNER, at="2026-12-21T09:00:00Z"),
        approval("sme", SME, at="2026-12-23T09:00:00Z"),
    )
    now = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
    found = break_glass_problems(
        record, needed(G1, regulatory=False), role="governance_board", days=2, now=now
    )
    assert any("SGN-003" in problem and "sme" in problem for problem in found)


def test_break_glass_without_the_board_fails() -> None:
    record = signoff("G1", approval("data_owner", OWNER), break_glass=True)
    found = break_glass_problems(
        record, needed(G1, regulatory=False), role="governance_board", days=2, now=FRIDAY
    )
    assert any("SGN-003" in problem for problem in found)


# --- regulatory: G3 and G4 have different approvers -----------------------------------------------


def test_shared_approvers_of_two_gates() -> None:
    lead, other = "lead.e@example.com", "lead.f@example.com"
    g3 = signoff("G3", approval("migration_lead", lead), approval("migration_lead", other))
    g4 = signoff("G4", approval("data_owner", OWNER), approval("uat_tester", lead))
    assert shared_approvers(g3, g4) == [lead]
    g4_clean = signoff("G4", approval("data_owner", OWNER), approval("uat_tester", SME))
    assert shared_approvers(g3, g4_clean) == []


def test_a_rejecting_principal_is_no_shared_approver() -> None:
    lead = "lead.e@example.com"
    g3 = signoff("G3", approval("migration_lead", lead), approval("migration_lead", SME))
    g4 = signoff("G4", approval("data_owner", OWNER), approval("uat_tester", lead, "reject"))
    assert shared_approvers(g3, g4) == []


# --- reviews on the forge (Q-047) -----------------------------------------------------------------


def reviews(*items: tuple[str, str]) -> list[Review]:
    return [
        Review(reviewer=login, state=state, submitted_at=f"2026-12-21T0{n}:00:00Z")
        for n, (login, state) in enumerate(items)
    ]


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (["APPROVED"], "APPROVED"),
        (["APPROVED", "CHANGES_REQUESTED"], "CHANGES_REQUESTED"),
        (["APPROVED", "CHANGES_REQUESTED", "COMMENTED"], "CHANGES_REQUESTED"),
        (["CHANGES_REQUESTED", "APPROVED"], "APPROVED"),
        (["APPROVED", "DISMISSED"], "DISMISSED"),
        (["APPROVED", "COMMENTED"], "APPROVED"),
        (["APPROVED", "PENDING"], "APPROVED"),
        (["COMMENTED"], None),
        ([], None),
    ],
)
def test_latest_deciding_review_counts(states: list[str], expected: str | None) -> None:
    items = reviews(*[("reviewer-a", state) for state in states])
    assert latest_decision(items, "reviewer-a") == expected


def test_reviews_of_other_logins_do_not_count() -> None:
    items = reviews(("reviewer-a", "APPROVED"), ("reviewer-b", "CHANGES_REQUESTED"))
    assert latest_decision(items, "reviewer-a") == "APPROVED"
    assert latest_decision(items, "reviewer-c") is None


class FakeForge:
    """An approvals binding that counts how often teams are read."""

    name = "fake"
    layer = "approvals"
    version = "0"

    def __init__(self) -> None:
        self.asked: list[str] = []

    def pull_request(self, number: int) -> PullRequest:
        return PullRequest(number=number, author="author-c", head_sha="0" * 40, state="open")

    def reviews(self, number: int) -> Sequence[Review]:
        return []

    def team_members(self, team: str) -> Sequence[str]:
        self.asked.append(team)
        return ["Member-A", "member-b"] if team == "example-org/retail-sme" else []

    def open_pull_request(self, *, title: str, head: str, base: str, body: str) -> PullRequest:
        raise AssertionError("not used")


def test_holding_a_role_through_a_team_or_a_login() -> None:
    forge = FakeForge()
    reader = ForgeReader(forge)
    assert reader.holds("@example-org/retail-sme", "member-a")
    assert reader.holds("@example-org/retail-sme", "MEMBER-B")
    assert not reader.holds("@example-org/retail-sme", "member-c")
    assert not reader.holds("@example-org/retail-uat", "member-a")
    assert reader.holds("@Solo-Owner", "solo-owner")
    assert not reader.holds("@solo-owner", "solo-owner-2")
    assert forge.asked.count("example-org/retail-sme") == 1  # read once per run


# --- small parts ----------------------------------------------------------------------------------


def test_condition_text_and_due_date() -> None:
    assert parse_condition("Finance confirms pending orders|2027-01-15") == (
        "Finance confirms pending orders",
        date(2027, 1, 15),
    )


@pytest.mark.parametrize(
    "text", ["no due date", "|2027-01-15", "text|2027-13-01", "text|15.01.2027"]
)
def test_malformed_conditions_are_refused(text: str) -> None:
    with pytest.raises(ConfigError):
        parse_condition(text)


@pytest.mark.parametrize(
    ("gate", "state"),
    [
        ("G1", "extracted"),
        ("G2", "ingestion_ready"),
        ("G3", "implemented"),
        ("G4", "uat"),
        ("G5", "shadow"),
        ("G6", "cut_over"),
    ],
)
def test_regression_target_is_the_state_before_the_gate(gate: str, state: str) -> None:
    assert regression_target(gate) == state


def test_example_record_is_a_valid_signoff(repo_root: Path) -> None:
    """`docs/examples/signoff.G4.yaml` is what SPEC 27.2 points to."""
    from harness.core.loading import parse_yaml

    path = repo_root / "docs/examples/signoff.G4.yaml"
    record = Signoff.model_validate(parse_yaml(path.read_text(encoding="utf-8")).data)
    assert record.gate == "G4"
