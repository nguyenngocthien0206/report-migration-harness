"""The governance of a project: profile, who holds which role, and the approval matrix."""

from __future__ import annotations

from dataclasses import dataclass

from harness.core.artifacts.base import ApprovalRule
from harness.core.artifacts.governance import ApprovalMatrix, PrincipalEntry, Principals, Roles
from harness.core.project import Project
from harness.errors import ConfigError

ANY = "*"
# Groups of roles.yaml that are not domains.
NOT_DOMAINS = ("platform", "enterprise", ANY)


@dataclass(frozen=True)
class Governance:
    """What `governance/` says about approvals."""

    roles: Roles
    principals: tuple[PrincipalEntry, ...]
    matrix: ApprovalMatrix

    @property
    def profile(self) -> str:
        """`solo` or `enterprise` (D-041)."""
        return self.roles.profile

    def owners(self, role: str, domain: str | None = None, *, strict: bool = False) -> list[str]:
        """Return the forge owners of a role: the domain's own first, else every group's.

        With `strict` the owners of other domains never stand in.
        """
        groups: dict[str, dict[str, list[str]]] = {
            str(group): {str(name): list(owners) for name, owners in members.items()}
            for group, members in self.roles.roles.items()
        }
        if domain is not None:
            mine = groups.get(domain, {})
            found = mine.get(role) or mine.get(ANY)
            if found:
                return list(found)
        owners: list[str] = []
        for name in sorted(groups):
            if domain is not None and name not in NOT_DOMAINS:
                continue
            for owner in groups[name].get(role) or groups[name].get(ANY) or []:
                if owner not in owners:
                    owners.append(owner)
        if not owners and domain is not None and not strict:
            return self.owners(role)
        return owners

    def email_of(self, login: str) -> str | None:
        """Return the e-mail that `principals.yaml` gives a forge login."""
        return next((p.email for p in self.principals if p.github == login), None)

    def login_of(self, email: str) -> str | None:
        """Return the forge login that `principals.yaml` gives an e-mail."""
        return next((p.github for p in self.principals if p.email == email), None)

    def solo_principal(self) -> str:
        """Return the e-mail of the one human of a `solo` project."""
        if len(self.principals) != 1:
            raise ConfigError(
                f"Profile `solo` needs exactly one principal in governance/principals.yaml, "
                f"not {len(self.principals)}."
            )
        return self.principals[0].email

    def gate_rule(self, gate: str) -> ApprovalRule:
        """Return who signs a gate."""
        rule: ApprovalRule = getattr(self.matrix.gates, gate)
        return rule


def load_governance(project: Project) -> Governance:
    """Read `governance/`, or explain what is missing."""
    roles = _one(project, "roles", "governance/roles.yaml")
    matrix = _one(project, "approval_matrix", "governance/approval_matrix.yaml")
    found = project.of("principals")
    principals = Principals.model_validate(found[0].data).principals if found else []
    return Governance(
        roles=Roles.model_validate(roles),
        principals=tuple(principals),
        matrix=ApprovalMatrix.model_validate(matrix),
    )


def has_governance(project: Project) -> bool:
    """Tell whether the project declares roles."""
    return bool(project.of("roles"))


def _one(project: Project, kind: str, path: str) -> dict[str, object]:
    found = project.of(kind)
    if not found:
        raise ConfigError(f"`{path}` is missing. Sign-offs need it (SPEC 26).")
    if found[0].error is not None:
        raise ConfigError(f"`{path}` cannot be read: {found[0].error}")
    return found[0].data
