"""Profile `enterprise`: forge approvals and separation of duties hold against a mocked GitHub.

Solved when: "`enterprise`: separation of duties holds against a mocked forge" (SPEC 26.1, 26.2,
27.2 step 3, D-041, Q-047). The forge is a local HTTP server; times of SGN-003 are fixed through
`Judge(now=...)`.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from signoff_support import (
    REPOSITORY,
    REVIEW,
    TOKEN,
    MockGitHub,
    clear_signoffs,
    free_port,
    harness,
    manifest,
    mock_github,
    principal_line,
    record,
    replace_text,
    rewrite_record,
)

from git_repo import isolate, put_at_state
from harness.bindings.approvals.git.github import GitHubForge
from harness.core.governance.forge import ForgeReader
from harness.core.governance.judge import Judge, Verdict
from harness.core.governance.model import load_governance
from harness.core.oracle import find_migration
from harness.core.project import Project

PEOPLE = {
    "retail-lead-a": "retail.lead.a@example.com",
    "retail-analyst-b": "retail.analyst.b@example.com",
    "retail-sme-c": "retail.sme.c@example.com",
    "retail-sme-d": "retail.sme.d@example.com",
    "platform-lead-e": "platform.lead.e@example.com",
    "platform-arch-f": "platform.arch.f@example.com",
    "board-chair-g": "board.chair.g@example.com",
    "author-h": "author.h@example.com",
}
TEAMS = {
    "example-org/retail-data-owners": ["retail-lead-a", "author-h"],
    "example-org/retail-sme": ["retail-sme-c", "retail-sme-d"],
    "example-org/retail-uat": ["retail-analyst-b", "retail-sme-d"],
    "example-org/migration-leads": ["platform-lead-e", "platform-arch-f"],
    "example-org/data-platform-owners": ["platform-lead-e", "platform-arch-f"],
    "example-org/data-governance-board": ["board-chair-g", "retail-lead-a"],
}
PR = 7
AUTHOR = "author-h"


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Path:
    root = Path(shutil.copytree(examples, tmp_path_factory.mktemp("enterprise") / "base"))
    clear_signoffs(root)
    put_at_state(root, "extracted")
    lines = "".join(principal_line(login, email) for login, email in PEOPLE.items())
    (root / "governance/principals.yaml").write_text(
        "principals:\n" + lines + REVIEW, encoding="utf-8"
    )
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def root(base: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(base, tmp_path / "project"))


@pytest.fixture
def mock() -> Iterator[MockGitHub]:
    with mock_github() as server:
        server.teams.update({team: list(members) for team, members in TEAMS.items()})
        server.pull(PR, AUTHOR)
        yield server


def run(root: Path, mock: MockGitHub, *args: str, code: int = 0) -> Any:
    return harness(root, *args, code=code, env=mock.env())


def request(root: Path, mock: MockGitHub, gate: str = "G1") -> None:
    run(root, mock, "signoff", "request", "RET-001", gate, "--by", PEOPLE[AUTHOR])


def decide(
    root: Path,
    mock: MockGitHub,
    gate: str,
    role: str,
    login: str,
    pr: int = PR,
    decision: str = "approve",
    code: int = 0,
) -> Any:
    args = ("--role", role, "--decision", decision, "--by", PEOPLE[login], "--pr", str(pr))
    return run(root, mock, "signoff", "record", "RET-001", gate, *args, code=code)


def g1(
    root: Path, mock: MockGitHub, owner: str = "retail-lead-a", sme: str = "retail-sme-c"
) -> None:
    """Record G1 by a data owner and an SME who both approved pull request 7."""
    request(root, mock)
    for login in {owner, sme}:
        mock.review(PR, login, "APPROVED")
    decide(root, mock, "G1", "data_owner", owner)
    decide(root, mock, "G1", "sme", sme)


def enter(root: Path, mock: MockGitHub, to: str = "analyzed", code: int = 0) -> str:
    args = ("state", "set", "RET-001", to, "--by", PEOPLE["retail-lead-a"])
    return str(run(root, mock, *args, code=code).message)


def g1_status(root: Path, mock: MockGitHub) -> dict[str, Any]:
    (row,) = run(root, mock, "signoff", "status", "RET-001").data["migrations"]
    found: dict[str, Any] = {item["gate"]: item for item in row["signoffs"]}["G1"]
    return found


def problems(root: Path, mock: MockGitHub) -> str:
    item = g1_status(root, mock)
    assert item["valid"] is False
    return "\n".join(item["problems"])


# --- the happy path -------------------------------------------------------------------------------


def test_forge_approved_record_opens_the_gate(root: Path, mock: MockGitHub) -> None:
    g1(root, mock)
    data = record(root, "G1")
    assert data["governance_profile"] == "enterprise"
    for item, login in zip(data["approvals"], ["retail-lead-a", "retail-sme-c"], strict=True):
        assert item["forge_approval"] == {
            "provider": "github",
            "pr": PR,
            "reviewer_login": login,
            "verified": True,
        }
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)
    assert manifest(root)["history"][-1]["signoff"] == "signoffs/G1.yaml"
    assert mock.unknown == []
    for seen in mock.seen:
        assert seen.headers["x-github-api-version"] == "2026-03-10"
        assert seen.headers["accept"] == "application/vnd.github+json"
        assert seen.headers["authorization"] == f"Bearer {TOKEN}"


def test_reviews_on_a_later_page_are_read(root: Path, mock: MockGitHub) -> None:
    for n in range(5):
        mock.review(PR, f"bystander-{n}", "COMMENTED")
    mock.page_size = 2
    g1(root, mock)
    enter(root, mock)
    assert any(seen.query.get("page") == ["4"] for seen in mock.seen)


def test_changes_requested_on_the_last_page_is_read(root: Path, mock: MockGitHub) -> None:
    mock.page_size = 1
    g1(root, mock)
    mock.review(PR, "retail-sme-c", "CHANGES_REQUESTED")
    assert "CHANGES_REQUESTED" in enter(root, mock, code=1)


def test_verified_in_the_file_is_ignored(root: Path, mock: MockGitHub) -> None:
    """The forge decides, not the flag that the record carries."""
    request(root, mock)
    decide(root, mock, "G1", "data_owner", "retail-lead-a")
    decide(root, mock, "G1", "sme", "retail-sme-c")
    assert {item["forge_approval"]["verified"] for item in record(root, "G1")["approvals"]} == {
        False
    }

    def claim(data: Any) -> None:
        for item in data["approvals"]:
            item["forge_approval"]["verified"] = True

    rewrite_record(root, "G1", claim)
    enter(root, mock, code=1)
    mock.review(PR, "retail-lead-a", "APPROVED")
    mock.review(PR, "retail-sme-c", "APPROVED")
    rewrite_record(
        root,
        "G1",
        lambda data: [i["forge_approval"].update(verified=False) for i in data["approvals"]],
    )
    enter(root, mock)


# --- separation of duties -------------------------------------------------------------------------


def test_the_author_cannot_approve_their_own_pull_request(root: Path, mock: MockGitHub) -> None:
    mock.pull(8, "retail-lead-a")
    request(root, mock)
    mock.review(8, "retail-lead-a", "APPROVED")
    mock.review(8, "retail-sme-c", "APPROVED")
    decide(root, mock, "G1", "data_owner", "retail-lead-a", pr=8)
    decide(root, mock, "G1", "sme", "retail-sme-c", pr=8)
    found = problems(root, mock)
    assert "retail-lead-a" in found
    assert "SGN-002" in found
    enter(root, mock, code=1)


def test_one_person_with_two_roles_is_not_two_humans(root: Path, mock: MockGitHub) -> None:
    mock.teams["example-org/retail-sme"].append("retail-lead-a")
    g1(root, mock, owner="retail-lead-a", sme="retail-lead-a")
    assert record(root, "G1")["status"] == "approved"
    assert "SGN-002" in problems(root, mock)
    enter(root, mock, code=1)


def test_a_missing_review_does_not_count(root: Path, mock: MockGitHub) -> None:
    request(root, mock)
    mock.review(PR, "retail-lead-a", "APPROVED")
    mock.review(PR, "retail-sme-c", "COMMENTED")
    decide(root, mock, "G1", "data_owner", "retail-lead-a")
    decide(root, mock, "G1", "sme", "retail-sme-c")
    assert "retail-sme-c" in problems(root, mock)
    enter(root, mock, code=1)


@pytest.mark.parametrize(
    ("later", "valid"),
    [
        (["CHANGES_REQUESTED"], False),
        (["CHANGES_REQUESTED", "COMMENTED"], False),
        (["DISMISSED"], False),
        (["CHANGES_REQUESTED", "APPROVED"], True),
        (["COMMENTED", "PENDING"], True),
    ],
    ids=["changes-requested", "then-commented", "dismissed", "approved-again", "comments-only"],
)
def test_the_latest_deciding_review_counts(
    root: Path, mock: MockGitHub, later: list[str], valid: bool
) -> None:
    g1(root, mock)
    for state in later:
        mock.review(PR, "retail-sme-c", state)
    assert g1_status(root, mock)["valid"] is valid
    enter(root, mock, code=0 if valid else 1)


def test_a_reviewer_outside_the_team_does_not_count(root: Path, mock: MockGitHub) -> None:
    g1(root, mock)
    mock.teams["example-org/retail-sme"].remove("retail-sme-c")
    assert "example-org/retail-sme" in problems(root, mock)
    enter(root, mock, code=1)


def test_record_refuses_a_principal_who_does_not_hold_the_role(
    root: Path, mock: MockGitHub
) -> None:
    """Interface: `record` exits 1 when the principal does not hold the role."""
    request(root, mock)
    mock.review(PR, "retail-analyst-b", "APPROVED")
    decide(root, mock, "G1", "sme", "retail-analyst-b", code=1)
    assert record(root, "G1")["approvals"] == []


def test_principals_map_the_login_to_another_email(root: Path, mock: MockGitHub) -> None:
    g1(root, mock)
    replace_text(
        root, "governance/principals.yaml", PEOPLE["retail-sme-c"], "someone.else@example.com"
    )
    assert "retail-sme-c" in problems(root, mock)
    enter(root, mock, code=1)


def test_a_borrowed_review_of_another_login_does_not_count(root: Path, mock: MockGitHub) -> None:
    g1(root, mock)
    mock.review(PR, "retail-sme-d", "APPROVED")
    rewrite_record(
        root,
        "G1",
        lambda data: data["approvals"][1]["forge_approval"].update(reviewer_login="retail-sme-d"),
    )
    assert "retail-sme-d" in problems(root, mock)


# --- the review belongs to the record's pull request, after the request --------------------------

RECORD_G1 = "migrations/RET-001-monthly-net-revenue/signoffs/G1.yaml"


def g1_on(root: Path, mock: MockGitHub, pr: int) -> None:
    """Record G1 with approvals backed by pull request `pr`, which both people approved."""
    request(root, mock)
    for login in ("retail-lead-a", "retail-sme-c"):
        mock.review(pr, login, "APPROVED")
    decide(root, mock, "G1", "data_owner", "retail-lead-a", pr=pr)
    decide(root, mock, "G1", "sme", "retail-sme-c", pr=pr)


def test_a_review_on_another_pull_request_does_not_count(root: Path, mock: MockGitHub) -> None:
    """The approvers approved pull request 9, which does not change the record."""
    mock.pull(9, AUTHOR, files=["transforms/mart/retail/mart_monthly_net_revenue.sql"])
    g1_on(root, mock, 9)
    found = problems(root, mock)
    assert "#9" in found
    assert RECORD_G1 in found
    enter(root, mock, code=1)


def test_a_closed_unmerged_pull_request_does_not_count(root: Path, mock: MockGitHub) -> None:
    mock.pull(9, AUTHOR, state="closed", merged=False)
    g1_on(root, mock, 9)
    assert "#9" in problems(root, mock)
    enter(root, mock, code=1)


def test_a_merged_pull_request_counts(root: Path, mock: MockGitHub) -> None:
    mock.pull(9, AUTHOR, state="closed", merged=True)
    g1_on(root, mock, 9)
    assert g1_status(root, mock)["valid"] is True
    enter(root, mock)


def test_a_review_before_the_request_does_not_count(root: Path, mock: MockGitHub) -> None:
    """An old approval on a reused pull request is no approval of this sign-off."""
    request(root, mock)
    mock.review(PR, "retail-lead-a", "APPROVED")
    mock.review(PR, "retail-sme-c", "APPROVED", at="2026-12-01T09:00:00Z")
    decide(root, mock, "G1", "data_owner", "retail-lead-a")
    decide(root, mock, "G1", "sme", "retail-sme-c")
    found = problems(root, mock)
    assert "retail-sme-c" in found
    enter(root, mock, code=1)


def test_too_many_files_to_find_the_record_does_not_count(root: Path, mock: MockGitHub) -> None:
    """GitHub lists at most 3000 files of a pull request (REFERENCES)."""
    many = [f"inventory/sources/generated/file-{n:04d}.csv" for n in range(3000)]
    mock.pull(9, AUTHOR, files=many)
    g1_on(root, mock, 9)
    assert "too many files" in problems(root, mock)


def test_an_approval_dated_in_the_future_does_not_count(root: Path, mock: MockGitHub) -> None:
    g1(root, mock)
    rewrite_record(root, "G1", lambda data: data["approvals"][1].update(at="2099-01-01T00:00:00Z"))
    assert "future" in problems(root, mock)
    enter(root, mock, code=1)


def test_only_the_approver_who_set_a_condition_closes_it(root: Path, mock: MockGitHub) -> None:
    request(root, mock)
    mock.review(PR, "retail-lead-a", "APPROVED")
    args = (
        "--role",
        "data_owner",
        "--decision",
        "approve_with_conditions",
        "--condition",
        "Finance confirms pending orders|2027-01-15",
        "--by",
        PEOPLE["retail-lead-a"],
        "--pr",
        str(PR),
    )
    run(root, mock, "signoff", "record", "RET-001", "G1", *args)
    path = root / RECORD_G1
    before = path.read_bytes()
    close = ("signoff", "close", "RET-001", "G1", "G1-C1", "--by")
    for other in ("retail-sme-c", "board-chair-g"):
        run(root, mock, *close, PEOPLE[other], code=1)
    assert path.read_bytes() == before
    run(root, mock, *close, PEOPLE["retail-lead-a"])
    assert record(root, "G1")["approvals"][0]["conditions"][0]["closed_at"] is not None


def test_an_unknown_principal_cannot_record(root: Path, mock: MockGitHub) -> None:
    request(root, mock)
    args = ("--role", "sme", "--decision", "approve", "--by", "stranger@example.com", "--pr", "7")
    run(root, mock, "signoff", "record", "RET-001", "G1", *args, code=1)


def test_enterprise_record_needs_the_pull_request(root: Path, mock: MockGitHub) -> None:
    request(root, mock)
    args = ("--role", "sme", "--decision", "approve", "--by", PEOPLE["retail-sme-c"])
    run(root, mock, "signoff", "record", "RET-001", "G1", *args, code=2)


# --- break-glass (SGN-003), with fixed times ------------------------------------------------------

FRIDAY = "2026-12-18T10:00:00Z"
REQUESTED = "2026-12-17T10:00:00Z"


def glass(
    root: Path, mock: MockGitHub, reviews: dict[str, str], recorded: dict[str, str] | None = None
) -> None:
    """A break-glass G1: the board alone on Friday, then the normal roles at the given times.

    `reviews` are the times of the forge's APPROVED reviews, which decide (SGN-003). `recorded`
    are the `at` values written into the record, the same as the reviews unless given.
    """
    request(root, mock)
    mock.review(PR, "board-chair-g", "APPROVED", at=FRIDAY)
    decide(root, mock, "G1", "governance_board", "board-chair-g")
    for role, login in (("data_owner", "retail-lead-a"), ("sme", "retail-sme-c")):
        if role in reviews:
            mock.review(PR, login, "APPROVED", at=reviews[role])
            decide(root, mock, "G1", role, login)
    written = {"governance_board": FRIDAY, **reviews, **(recorded or {})}

    def times(data: Any) -> None:
        data["break_glass"] = True
        data["requested_at"] = REQUESTED
        for item in data["approvals"]:
            item["at"] = written[str(item["role"])]

    rewrite_record(root, "G1", times)


def judge(root: Path, mock: MockGitHub, now: datetime) -> Verdict:
    project = Project.load(root)
    forge = GitHubForge(provider="github", api_url=mock.url, repository=REPOSITORY, token=TOKEN)
    verdict = Judge(project, load_governance(project), now, ForgeReader(forge)).verdict(
        find_migration(project, "RET-001"), "G1"
    )
    assert verdict is not None
    return verdict


def test_break_glass_alone_counts_in_time(root: Path, mock: MockGitHub) -> None:
    """SPEC 26.1: `governance_board` may approve an emergency change alone."""
    glass(root, mock, {})
    verdict = judge(root, mock, datetime(2026, 12, 21, 12, 0, tzinfo=UTC))  # Monday
    assert verdict.problems == ()
    assert verdict.valid


def test_break_glass_alone_fails_after_two_business_days(root: Path, mock: MockGitHub) -> None:
    glass(root, mock, {})
    verdict = judge(root, mock, datetime(2026, 12, 22, 10, 1, tzinfo=UTC))  # Tuesday, late
    assert not verdict.valid
    assert any("SGN-003" in problem for problem in verdict.problems)


def test_break_glass_reviewed_in_time_counts_later(root: Path, mock: MockGitHub) -> None:
    glass(root, mock, {"data_owner": "2026-12-21T09:00:00Z", "sme": "2026-12-22T09:00:00Z"})
    verdict = judge(root, mock, datetime(2027, 1, 8, 12, 0, tzinfo=UTC))
    assert not any("SGN-003" in problem for problem in verdict.problems)
    assert verdict.valid


def test_break_glass_reviewed_too_late_fails(root: Path, mock: MockGitHub) -> None:
    glass(root, mock, {"data_owner": "2026-12-21T09:00:00Z", "sme": "2026-12-23T09:00:00Z"})
    verdict = judge(root, mock, datetime(2026, 12, 23, 12, 0, tzinfo=UTC))
    assert any("SGN-003" in problem for problem in verdict.problems)


def test_break_glass_uses_the_forge_times_not_the_record(root: Path, mock: MockGitHub) -> None:
    """The record says the SME approved on Monday; the forge says Wednesday: too late."""
    glass(
        root,
        mock,
        {"data_owner": "2026-12-21T09:00:00Z", "sme": "2026-12-23T09:00:00Z"},
        recorded={"sme": "2026-12-21T10:00:00Z"},
    )
    verdict = judge(root, mock, datetime(2026, 12, 23, 12, 0, tzinfo=UTC))
    assert any("SGN-003" in problem for problem in verdict.problems)


def test_break_glass_start_is_the_forge_review_of_the_board(root: Path, mock: MockGitHub) -> None:
    """A board approval backdated in the record does not move the deadline: the forge's does."""
    glass(root, mock, {}, recorded={"governance_board": "2026-12-21T12:00:00Z"})
    # The record says Monday (deadline Wednesday); the forge says Friday (deadline Tuesday).
    verdict = judge(root, mock, datetime(2026, 12, 22, 12, 0, tzinfo=UTC))
    assert not verdict.valid
    assert any("SGN-003" in problem for problem in verdict.problems)


# --- regulatory: G3 and G4 approvers differ -------------------------------------------------------


def later_gates(root: Path, mock: MockGitHub, uat_tester: str) -> dict[str, dict[str, Any]]:
    replace_text(
        root,
        "migrations/RET-001-monthly-net-revenue/migration.yaml",
        "regulatory: false",
        "regulatory: true",
    )
    mock.teams["example-org/retail-uat"].append("platform-lead-e")
    request(root, mock, "G3")
    request(root, mock, "G4")
    for login in ("platform-lead-e", "platform-arch-f", "retail-lead-a", uat_tester):
        mock.review(PR, login, "APPROVED")
    decide(root, mock, "G3", "migration_lead", "platform-lead-e")
    decide(root, mock, "G3", "migration_lead", "platform-arch-f")
    decide(root, mock, "G4", "data_owner", "retail-lead-a")
    decide(root, mock, "G4", "uat_tester", uat_tester)
    (row,) = run(root, mock, "signoff", "status", "RET-001").data["migrations"]
    return {item["gate"]: item for item in row["signoffs"]}


def test_regulatory_g3_and_g4_share_no_approver(root: Path, mock: MockGitHub) -> None:
    found = later_gates(root, mock, "platform-lead-e")
    assert found["G4"]["valid"] is False
    assert any(PEOPLE["platform-lead-e"] in problem for problem in found["G4"]["problems"])


def test_regulatory_g3_and_g4_with_different_approvers_count(root: Path, mock: MockGitHub) -> None:
    found = later_gates(root, mock, "retail-analyst-b")
    assert (found["G3"]["valid"], found["G4"]["valid"]) == (True, True)


# --- governance audit -----------------------------------------------------------------------------

AUDIT_ROLES = """\
profile: enterprise
forge: {type: github, org: example-org}
min_team_members: 2
roles:
  retail:
    data_owner: ["@example-org/retail-data-owners"]
    sme: ["@example-org/retail-sme"]
  platform:
    platform_owner: ["@example-org/data-platform-owners"]
"""
AUDITED = [
    "retail-lead-a",
    "author-h",
    "retail-sme-c",
    "retail-sme-d",
    "platform-lead-e",
    "platform-arch-f",
]


@pytest.fixture
def audited(root: Path) -> Path:
    (root / "governance/roles.yaml").write_text(AUDIT_ROLES, encoding="utf-8")
    lines = "".join(principal_line(login, PEOPLE[login]) for login in AUDITED)
    (root / "governance/principals.yaml").write_text(
        "principals:\n" + lines + REVIEW, encoding="utf-8"
    )
    return root


def audit_findings(root: Path, mock: MockGitHub, code: int) -> list[str]:
    data = run(root, mock, "governance", "audit", code=code).data
    assert {item["rule"] for item in data["findings"]} <= {"governance/audit"}
    return [str(item["message"]) for item in data["findings"]]


def test_audit_of_matching_teams_and_principals_passes(audited: Path, mock: MockGitHub) -> None:
    assert audit_findings(audited, mock, 0) == []
    assert all(seen.path.startswith("/orgs/example-org/teams/") for seen in mock.seen)


def test_audit_finds_a_team_below_the_minimum(audited: Path, mock: MockGitHub) -> None:
    mock.teams["example-org/retail-sme"] = ["retail-sme-c"]
    found = audit_findings(audited, mock, 1)
    assert any("retail-sme" in message for message in found)


def test_audit_finds_a_member_missing_from_principals(audited: Path, mock: MockGitHub) -> None:
    mock.teams["example-org/retail-sme"].append("new-joiner-z")
    found = audit_findings(audited, mock, 1)
    assert any("new-joiner-z" in message for message in found)


def test_audit_finds_a_principal_in_no_team(audited: Path, mock: MockGitHub) -> None:
    path = audited / "governance/principals.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("review:", principal_line("leaver-y", "leaver.y@example.com") + "review:"),
        encoding="utf-8",
    )
    found = audit_findings(audited, mock, 1)
    assert any("leaver-y" in message for message in found)


def test_audit_minimum_is_two_even_when_roles_ask_for_less(audited: Path, mock: MockGitHub) -> None:
    """SPEC 26.1: each approval team has at least two members."""
    replace_text(audited, "governance/roles.yaml", "min_team_members: 2\n", "min_team_members: 1\n")
    mock.teams["example-org/retail-sme"] = ["retail-sme-c"]
    found = audit_findings(audited, mock, 1)
    assert any("retail-sme" in message for message in found)


def test_audit_minimum_defaults_to_two(audited: Path, mock: MockGitHub) -> None:
    replace_text(audited, "governance/roles.yaml", "min_team_members: 2\n", "")
    mock.teams["example-org/data-platform-owners"] = ["platform-lead-e"]
    found = audit_findings(audited, mock, 1)
    assert any("data-platform-owners" in message for message in found)


def test_audit_finds_a_person_as_owner(audited: Path, mock: MockGitHub) -> None:
    """Roles go to teams in `enterprise`, never to one person (SPEC 26.1)."""
    replace_text(
        audited,
        "governance/roles.yaml",
        'sme: ["@example-org/retail-sme"]',
        'sme: ["@example-org/retail-sme", "@retail-sme-c"]',
    )
    found = audit_findings(audited, mock, 1)
    assert any("@retail-sme-c" in message for message in found)


def test_audit_with_a_refused_token_is_a_configuration_error(
    audited: Path, mock: MockGitHub
) -> None:
    harness(audited, "governance", "audit", code=2, env={**mock.env(), "GITHUB_TOKEN": "wrong"})


def test_audit_without_the_forge_is_an_infrastructure_error(audited: Path) -> None:
    env: dict[str, str | None] = {
        "GITHUB_API_URL": f"http://127.0.0.1:{free_port()}",
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_TOKEN": TOKEN,
    }
    harness(audited, "governance", "audit", code=3, env=env)


def test_audit_without_a_repository_is_a_configuration_error(audited: Path) -> None:
    harness(audited, "governance", "audit", code=2, env={"GITHUB_TOKEN": TOKEN})
