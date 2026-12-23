"""One decision of one person: who may take it, and how a record holds it (SPEC 27.2)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from harness.core.artifacts.governance import Approval
from harness.core.governance.forge import ForgeReader, approval_problems
from harness.core.governance.model import Governance
from harness.core.governance.rules import is_agent
from harness.errors import CheckFailedError, ConfigError, HarnessError

DECISIONS = ("approve", "reject", "approve_with_conditions")


@dataclass(frozen=True)
class Decision:
    """One decision as `harness signoff record` and `harness refdata approve` take it."""

    role: str
    principal: str
    decision: str
    conditions: tuple[tuple[str, date], ...] = ()
    comment: str | None = None
    pr: int | None = None
    extra: tuple[str, ...] = ()


def check_choice(item: Decision) -> None:
    """Refuse an agent, an unknown decision, and conditions that are not written down."""
    if is_agent(item.principal):
        raise CheckFailedError("An agent never approves (SGN-001). A human runs this command.")
    if item.decision not in DECISIONS:
        raise ConfigError(f"Decision is one of {', '.join(DECISIONS)}, not `{item.decision}`.")
    if item.decision == "approve_with_conditions" and not item.conditions:
        raise CheckFailedError("`approve_with_conditions` needs at least one --condition.")


def check_person(
    governance: Governance, reader: ForgeReader | None, item: Decision, domain: str | None
) -> None:
    """Refuse a person who is not the principal, or who does not hold the role."""
    if governance.profile == "solo":
        if item.principal != governance.solo_principal():
            raise CheckFailedError(
                f"`{item.principal}` is not the principal of this `solo` project "
                f"({governance.solo_principal()})."
            )
    elif governance.login_of(item.principal) is None:
        raise CheckFailedError(f"governance/principals.yaml does not know `{item.principal}`.")
    elif item.pr is None:
        raise ConfigError("Profile `enterprise` needs --pr with the pull request you reviewed.")
    elif reader is not None:
        login = governance.login_of(item.principal) or ""
        owners = governance.owners(item.role, domain)
        if not any(reader.holds(owner, login) for owner in owners):
            raise CheckFailedError(
                f"`{login}` is not in {', '.join(owners) or 'any owner'} of role `{item.role}`."
            )


def condition_rows(item: Decision, prefix: str, number: int) -> list[dict[str, Any]]:
    """Return the conditions of a decision as a record holds them, numbered after `number`."""
    return [
        {"id": f"{prefix}{number + index}", "text": text, "due": due.isoformat(), "closed_at": None}
        for index, (text, due) in enumerate(item.conditions, start=1)
    ]


def forge_approval(
    governance: Governance,
    reader: ForgeReader | None,
    item: Decision,
    domain: str | None,
    *,
    path: str,
    since: datetime,
) -> dict[str, Any]:
    """Return the `forge_approval` block of an `enterprise` decision, verified when possible."""
    backed = {
        "provider": governance.roles.forge.type,
        "pr": item.pr,
        "reviewer_login": governance.login_of(item.principal) or "",
        "verified": False,
    }
    if reader is not None:
        approval = Approval.model_validate(
            {
                "role": item.role,
                "principal": item.principal,
                "at": "2000-01-01T00:00:00Z",
                "decision": "approve",
                "evidence": [{"path": "-", "sha256": "0" * 64}],
                "forge_approval": backed,
            }
        )
        try:
            problems, _ = approval_problems(
                governance, approval, domain, reader, path=path, since=since
            )
        except HarnessError as error:
            problems = [str(error)]
        backed["verified"] = not problems
    return backed


def parse_condition(text: str) -> tuple[str, date]:
    """Read `--condition "<text>|<YYYY-MM-DD>"`."""
    found = re.fullmatch(r"(.+)\|(\d{4}-\d{2}-\d{2})", text.strip())
    if not found or not found[1].strip():
        raise ConfigError(f'A condition is written "text|YYYY-MM-DD", not `{text}`.')
    try:
        return found[1].strip(), date.fromisoformat(found[2])
    except ValueError as error:
        raise ConfigError(f"`{found[2]}` is no date.") from error
