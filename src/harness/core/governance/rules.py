"""Rules of a sign-off that need nothing but the record and the matrix (SPEC 26.2, 27.2)."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from harness.core.artifacts.base import ApprovalRule
from harness.core.artifacts.governance import Approval, Signoff

APPROVING = ("approve", "approve_with_conditions")


class Decided(Protocol):
    """A record that people approve: a gate sign-off, or a change of reference data."""

    @property
    def approvals(self) -> list[Approval]:
        """The decisions so far."""

    @property
    def requested_at(self) -> str:
        """When the approvals were asked for."""


def is_agent(principal: str) -> bool:
    """Tell whether a principal is an agent. Agents never approve (SPEC 26.1)."""
    return principal.strip().startswith("agent:")


@dataclass(frozen=True)
class Needed:
    """The roles a gate needs: every one of `all_of`, and one of `any_of`."""

    all_of: tuple[str, ...]
    any_of: tuple[str, ...]

    def missing(self, approved: Collection[str]) -> list[str]:
        """Return the roles, or role choices, that no approval covers yet."""
        found = [role for role in self.all_of if role not in approved]
        if self.any_of and not set(approved).intersection(self.any_of):
            found.append(" or ".join(self.any_of))
        return found

    @property
    def roles(self) -> tuple[str, ...]:
        """Every role that may approve."""
        return (*self.all_of, *self.any_of)


def needed(
    rule: ApprovalRule,
    *,
    regulatory: bool,
    control_figures: bool = False,
    only: Sequence[str] = (),
) -> Needed:
    """Return the roles a gate or an artifact needs. `only` replaces the rule, as for G6-lite.

    `control_figures`: the change moves numbers that a control figure stands behind (SPEC 33.2).
    """
    if only:
        return Needed(tuple(only), ())
    extra = [*rule.add_if_regulatory] if regulatory else []
    extra += rule.add_if_control_figure_impact if control_figures else []
    return Needed(tuple(dict.fromkeys([*rule.all_of, *extra])), tuple(rule.any_of))


def approving(record: Decided) -> list[Approval]:
    """Return the approvals that say yes."""
    return [item for item in record.approvals if item.decision in APPROVING]


def status_of(record: Decided, need: Needed, changed: Sequence[str]) -> str:
    """Compute `status` (SPEC 27.2). Changed evidence wins over everything else."""
    if changed:
        return "invalidated"
    if any(item.decision == "reject" for item in record.approvals):
        return "rejected"
    if need.missing({str(item.role) for item in approving(record)}):
        return "pending"
    if open_conditions(record):
        return "approved_with_open_conditions"
    return "approved"


def open_conditions(record: Decided) -> list[str]:
    """Return the ids of conditions that are not closed."""
    return [
        condition.id
        for item in record.approvals
        for condition in item.conditions
        if condition.closed_at is None
    ]


def agent_problems(record: Decided) -> list[str]:
    """SGN-001: an approval by an agent makes the record invalid."""
    return [
        f"`{item.principal}` is an agent, and agents never approve (SGN-001)."
        for item in record.approvals
        if is_agent(item.principal)
    ]


def separation_problems(
    record: Decided, *, authors: set[str], min_humans: int, author_cannot_approve: bool
) -> list[str]:
    """SGN-002: enough distinct humans approve, and none of them wrote the change."""
    found = []
    people = {item.principal for item in approving(record)}
    if author_cannot_approve:
        for principal in sorted(people & authors):
            found.append(f"`{principal}` wrote the change and cannot approve it (SGN-002).")
    others = people - authors if author_cannot_approve else people
    if len(others) < min_humans:
        what = f"Gate {record.gate}" if isinstance(record, Signoff) else "The change"
        found.append(
            f"{what} needs {min_humans} distinct humans who did not write the change; "
            f"it has {len(others)} (SGN-002)."
        )
    return found


def business_deadline(start: datetime, days: int) -> datetime:
    """Return the moment `days` business days (Monday to Friday) after `start`."""
    moment, left = start, days
    while left:
        moment += timedelta(days=1)
        if moment.weekday() < 5:
            left -= 1
    return moment


def recorded_time(item: Approval) -> datetime:
    """Return `at` of an approval."""
    return parse_time(item.at)


def break_glass_problems(
    record: Signoff,
    need: Needed,
    *,
    role: str,
    days: int,
    now: datetime,
    time_of: Callable[[Approval], datetime] = recorded_time,
) -> list[str]:
    """SGN-003: a break-glass approval gets its review by the normal roles in time.

    `time_of` says when an approval was given: the forge's review time in `enterprise`.
    """
    urgent = [item for item in approving(record) if item.role == role]
    if not urgent:
        return [f"A break-glass sign-off needs an approval by `{role}` (SGN-003)."]
    deadline = business_deadline(time_of(urgent[0]), days)
    in_time = {
        item.role
        for item in approving(record)
        if item is not urgent[0] and time_of(item) <= deadline
    }
    missing = need.missing(in_time)
    if missing and now > deadline:
        return [
            f"The break-glass approval was not reviewed by {', '.join(missing)} within {days} "
            f"business days (SGN-003)."
        ]
    return []


def shared_approvers(first: Signoff, second: Signoff) -> list[str]:
    """Return who approved both gates, for regulatory migrations (SPEC 26.2)."""
    one = {item.principal for item in approving(first)}
    return sorted(one & {item.principal for item in approving(second)})


def parse_time(text: str) -> datetime:
    """Read a `DateTime` of the models."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))
