"""`harness governance audit`: do roles, teams and principals still agree (SPEC 26.1)?"""

from __future__ import annotations

from collections.abc import Iterator

from harness.core.governance.forge import ForgeReader
from harness.core.governance.model import Governance
from harness.interfaces import Finding

RULE = "governance/audit"
MIN_TEAM = 2  # SPEC 26.1: every enterprise team has at least two members


def _finding(message: str, location: str = "governance/roles.yaml") -> Finding:
    return Finding(rule=RULE, severity="error", message=message, location=location)


def owners(governance: Governance) -> list[str]:
    """Return every owner that `roles.yaml` names, sorted."""
    return sorted(
        {
            owner
            for members in governance.roles.roles.values()
            for found in members.values()
            for owner in found
        }
    )


def audit(governance: Governance, reader: ForgeReader | None) -> Iterator[Finding]:
    """Yield what disagrees: solo needs one human everywhere, enterprise needs real teams."""
    logins = {principal.github.casefold() for principal in governance.principals}
    if governance.profile == "solo":
        if len(governance.principals) != 1:
            yield _finding(
                f"Profile `solo` has exactly one principal, not {len(governance.principals)}.",
                "governance/principals.yaml",
            )
        for owner in owners(governance):
            if owner.removeprefix("@").casefold() not in logins or "/" in owner:
                yield _finding(f"`{owner}` is not the one principal of this `solo` project.")
        return
    if reader is None:
        yield _finding("No forge is configured, so the teams cannot be read.")
        return
    seen: set[str] = set()
    least = max(MIN_TEAM, governance.roles.min_team_members)
    for owner in owners(governance):
        name = owner.removeprefix("@")
        if "/" not in name:
            name = name.casefold()
            seen.add(name)
            yield _finding(f"`{owner}` is a person; roles go to teams in `enterprise` (SPEC 26.1).")
            if name not in logins:
                yield _finding(f"`{owner}` is not in governance/principals.yaml.")
            continue
        members = sorted(reader.members(name))  # a forge that cannot be read is no finding
        seen.update(members)
        if len(members) < least:
            yield _finding(f"Team `{owner}` has {len(members)} members; it needs at least {least}.")
        for member in members:
            if member not in logins:
                yield _finding(
                    f"`{member}` of team `{owner}` is not in governance/principals.yaml.",
                    "governance/principals.yaml",
                )
    for login in sorted(logins - seen):
        yield _finding(
            f"`{login}` of governance/principals.yaml holds no role.", "governance/principals.yaml"
        )
