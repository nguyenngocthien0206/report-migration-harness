"""Profile `enterprise`: every approval is backed by a review on the forge (SPEC 26.2, D-041)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from harness.core.artifacts.governance import Approval, Signoff
from harness.core.governance.model import Governance
from harness.core.governance.rules import (
    Decided,
    Needed,
    approving,
    break_glass_problems,
    parse_time,
    separation_problems,
    shared_approvers,
)
from harness.core.loading import decode, parse_yaml
from harness.core.oracle import content_digest
from harness.errors import HarnessError
from harness.interfaces import ApprovalsBinding, PullRequest, Review

# Reviews that change whether a reviewer approves. `COMMENTED` and `PENDING` do not (Q-047).
DECIDING = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")
LISTED_FILES = 3000  # GitHub lists at most this many files of a pull request (REFERENCES)
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

# A file as a commit holds it, None when the commit or the file is not there.
Snapshot = Callable[[str, str], bytes | None]
# The default evidence of the gate as a commit holds it, None when it cannot be read.
Reviewed = Callable[[str], Sequence[str] | None]


def latest_decision(reviews: Sequence[Review], login: str) -> str | None:
    """Return the state of the last review of a login that approves or not, None without one."""
    found = [item for item in reviews if item.reviewer == login and item.state in DECIDING]
    return found[-1].state if found else None


class ForgeReader:
    """Reads the forge once per pull request and team while records are judged."""

    def __init__(self, forge: ApprovalsBinding) -> None:
        """Wrap a binding."""
        self._forge = forge
        self._pulls: dict[int, tuple[PullRequest, Sequence[Review]]] = {}
        self._files: dict[int, set[str]] = {}
        self._teams: dict[str, set[str]] = {}

    def pull(self, number: int) -> tuple[PullRequest, Sequence[Review]]:
        """Return a pull request and its reviews."""
        if number not in self._pulls:
            self._pulls[number] = (self._forge.pull_request(number), self._forge.reviews(number))
        return self._pulls[number]

    def files(self, number: int) -> set[str]:
        """Return the paths a pull request changes."""
        if number not in self._files:
            self._files[number] = set(self._forge.files(number))
        return self._files[number]

    def approving_review(self, item: Approval) -> Review | None:
        """Return the last `APPROVED` review behind an approval, None without one."""
        backed = item.forge_approval
        if backed is None:
            return None
        _, reviews = self.pull(backed.pr)
        found = [
            review
            for review in reviews
            if review.reviewer == backed.reviewer_login and review.state == "APPROVED"
        ]
        return found[-1] if found else None

    def approved_at(self, item: Approval) -> datetime | None:
        """Return when the review behind an approval approved, as the forge says."""
        review = self.approving_review(item)
        return parse_time(review.submitted_at) if review and review.submitted_at else None

    def members(self, team: str) -> set[str]:
        """Return the logins of team `org/team`, in lower case."""
        if team not in self._teams:
            self._teams[team] = {member.casefold() for member in self._forge.team_members(team)}
        return self._teams[team]

    def holds(self, owner: str, login: str) -> bool:
        """Tell whether a login is an owner of `roles.yaml`: `@login` or a member of `@org/team`."""
        name = owner.removeprefix("@")
        if "/" not in name:
            return name.casefold() == login.casefold()
        return login.casefold() in self.members(name)


def forge_problems(
    governance: Governance,
    record: Decided,
    need: Needed,
    *,
    domain: str | None,
    reader: ForgeReader | None,
    now: datetime,
    path: str,
    min_humans: int | None = None,
    snapshot: Snapshot | None = None,
    reviewed: Reviewed | None = None,
) -> list[str]:
    """Return why an `enterprise` record does not count: reviews, teams and separation.

    Each approval is backed by an `APPROVED` review on a pull request that changes the record,
    is open or merged, and was reviewed after the sign-off was requested (SPEC 27.2 step 3).
    With `snapshot`, the commit that review saw holds the approved evidence and the same
    request (Q-047). Break-glass times are the forge's, not the record's.
    """
    if reader is None:
        return ["No forge is configured, so the reviews behind the approvals cannot be checked."]
    found: list[str] = []
    authors: set[str] = set()
    for item in approving(record):
        try:
            problems, author = approval_problems(
                governance,
                item,
                domain,
                reader,
                path=path,
                since=parse_time(record.requested_at),
                snapshot=snapshot,
                reviewed=reviewed,
            )
        except HarnessError as error:
            found.append(f"The forge cannot be read for `{item.principal}`: {error}")
            continue
        found.extend(problems)
        if author:
            authors.add(governance.email_of(author) or author)
    rules = governance.matrix.separation_of_duties
    found.extend(
        separation_problems(
            record,
            authors=authors,
            min_humans=min_humans or rules.min_distinct_humans_per_gate,
            author_cannot_approve=rules.author_cannot_approve,
        )
    )
    if isinstance(record, Signoff) and record.break_glass:
        if rules.break_glass is None:
            found.append("The approval matrix allows no break-glass sign-off (SGN-003).")
        else:
            found.extend(
                break_glass_problems(
                    record,
                    need,
                    role=str(rules.break_glass.role),
                    days=rules.break_glass.post_hoc_review_business_days,
                    now=now,
                    time_of=lambda item: _forge_time(reader, item),
                )
            )
    return found


def _forge_time(reader: ForgeReader, item: Approval) -> datetime:
    """Return when the forge says an approval was given; far in the future without a review."""
    try:
        found = reader.approved_at(item)
    except HarnessError:
        found = None
    return found or datetime.max.replace(tzinfo=UTC)


def approval_problems(
    governance: Governance,
    item: Approval,
    domain: str | None,
    reader: ForgeReader,
    *,
    path: str | None = None,
    since: datetime | None = None,
    snapshot: Snapshot | None = None,
    reviewed: Reviewed | None = None,
) -> tuple[list[str], str | None]:
    """Check one approval against its review. Return the problems and the pull request author.

    `path` is the record the pull request must change, `since` when the sign-off was requested.
    `snapshot` reads files at the commit the review saw, to check what was approved, and
    `reviewed` gives the gate's default evidence at that commit, which the approval must cover.
    """
    backed = item.forge_approval
    who = f"`{item.principal}` ({item.role})"
    if backed is None:
        return [f"{who} names no review on the forge (`forge_approval`)."], None
    if backed.provider != governance.roles.forge.type:
        return [f"{who} names a review on `{backed.provider}`, not on the project forge."], None
    pull, reviews = reader.pull(backed.pr)
    login = backed.reviewer_login
    found = []
    state = latest_decision(reviews, login)
    if state != "APPROVED":
        found.append(
            f"{who}: the last review of `{login}` on pull request #{backed.pr} is "
            f"{f'`{state}`' if state else 'missing'}, not `APPROVED`."
        )
    if pull.state != "open" and not pull.merged:
        found.append(f"{who}: pull request #{backed.pr} was closed without merging.")
    files = reader.files(backed.pr) if path is not None else set()
    if path is not None and path not in files:
        found.append(
            f"{who}: pull request #{backed.pr} has too many files to tell whether it changes "
            f"`{path}`."
            if len(files) >= LISTED_FILES
            else f"{who}: pull request #{backed.pr} does not change `{path}`."
        )
    review = reader.approving_review(item) if state == "APPROVED" else None
    if snapshot is not None and path is not None and review is not None:
        found.extend(_seen_problems(who, backed.pr, review, item, path, since, snapshot))
        found.extend(_unseen_problems(who, review, item, reviewed))
    approved = reader.approved_at(item)
    if since is not None and approved is not None and approved < since:
        found.append(
            f"{who}: the review of `{login}` on pull request #{backed.pr} came before the "
            "sign-off was requested."
        )
    if login.casefold() == pull.author.casefold():
        found.append(f"{who}: `{login}` opened pull request #{backed.pr} and cannot approve it.")
    email = governance.email_of(login)
    if email != item.principal:
        found.append(
            f"{who}: governance/principals.yaml maps `{login}` to "
            f"{f'`{email}`' if email else 'nobody'}, not to `{item.principal}`."
        )
    owners = governance.owners(str(item.role), domain)
    if not any(reader.holds(owner, login) for owner in owners):
        found.append(
            f"{who}: `{login}` is not in {', '.join(owners) or 'any owner'} of role `{item.role}`."
        )
    return found, pull.author


def _seen_problems(
    who: str,
    pr: int,
    review: Review,
    item: Approval,
    path: str,
    since: datetime | None,
    snapshot: Snapshot,
) -> list[str]:
    """The commit a review saw holds the record of the same request and the approved evidence.

    Otherwise an old approval would approve evidence changed after the review (Q-047).
    """
    commit = review.commit_id
    if not COMMIT.fullmatch(commit):
        return [f"{who}: the review on pull request #{pr} names no commit."]
    seen = snapshot(commit, path)
    if seen is None:
        return [
            f"{who}: commit {commit[:12]}, which the review on pull request #{pr} saw, is not in "
            f"this repository or does not hold `{path}`. Fetch the full history."
        ]
    try:
        requested = parse_yaml(decode(seen)).data.get("requested_at")
        same = since is not None and parse_time(str(requested)) == since
    except (HarnessError, AttributeError, ValueError):
        same = False
    found = []
    if not same:
        found.append(
            f"{who}: at commit {commit[:12]}, which the review saw, `{path}` is not the same "
            "request."
        )
    for evidence in item.evidence:
        content = snapshot(commit, evidence.path)
        if content is None or content_digest(content) != evidence.sha256:
            found.append(
                f"{who}: `{evidence.path}` at commit {commit[:12]}, which the review saw, is not "
                "the file the record approves."
            )
    return found


def _unseen_problems(
    who: str, review: Review, item: Approval, reviewed: Reviewed | None
) -> list[str]:
    """The approval covers the gate's evidence as the review saw it, deleted files included."""
    if reviewed is None or not COMMIT.fullmatch(review.commit_id):
        return []  # a missing commit is reported by `_seen_problems`
    commit = review.commit_id
    wanted = reviewed(commit)
    if wanted is None:
        return [f"{who}: the migration cannot be read at commit {commit[:12]}, which was reviewed."]
    missing = sorted(set(wanted) - {evidence.path for evidence in item.evidence})
    if not missing:
        return []
    return [
        f"{who}: at commit {commit[:12]}, which the review saw, the gate's evidence also held "
        f"{', '.join(missing)}, which the approval leaves out."
    ]


def regulatory_problems(
    governance: Governance, gate: str, record: Signoff, other: Callable[[str], Signoff | None]
) -> list[str]:
    """Regulatory migrations: the pairs of gates in the matrix have different approvers."""
    found = []
    for pair in governance.matrix.separation_of_duties.regulatory_distinct_approvers:
        if gate not in pair:
            continue
        partner = pair[1] if pair[0] == gate else pair[0]
        second = other(str(partner))
        if second is None:
            continue
        for principal in shared_approvers(record, second):
            found.append(
                f"`{principal}` approved both {gate} and {partner}; a regulatory migration needs "
                "different people (SPEC 26.2)."
            )
    return found
