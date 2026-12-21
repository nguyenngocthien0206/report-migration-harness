"""Profile `enterprise`: every approval is backed by a review on the forge (SPEC 26.2, D-041)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime

from harness.core.artifacts.governance import Approval, Signoff
from harness.core.governance.model import Governance
from harness.core.governance.rules import (
    Needed,
    approving,
    break_glass_problems,
    separation_problems,
    shared_approvers,
)
from harness.errors import HarnessError
from harness.interfaces import ApprovalsBinding, PullRequest, Review

# Reviews that change whether a reviewer approves. `COMMENTED` and `PENDING` do not (Q-047).
DECIDING = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")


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
        self._teams: dict[str, set[str]] = {}

    def pull(self, number: int) -> tuple[PullRequest, Sequence[Review]]:
        """Return a pull request and its reviews."""
        if number not in self._pulls:
            self._pulls[number] = (self._forge.pull_request(number), self._forge.reviews(number))
        return self._pulls[number]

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
    record: Signoff,
    need: Needed,
    *,
    domain: str | None,
    reader: ForgeReader | None,
    now: datetime,
    min_humans: int | None = None,
) -> list[str]:
    """Return why an `enterprise` record does not count: reviews, teams and separation."""
    if reader is None:
        return ["No forge is configured, so the reviews behind the approvals cannot be checked."]
    found: list[str] = []
    authors: set[str] = set()
    for item in approving(record):
        try:
            problems, author = approval_problems(governance, item, domain, reader)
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
    if record.break_glass:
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
                )
            )
    return found


def approval_problems(
    governance: Governance, item: Approval, domain: str | None, reader: ForgeReader
) -> tuple[list[str], str | None]:
    """Check one approval against its review. Return the problems and the pull request author."""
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
