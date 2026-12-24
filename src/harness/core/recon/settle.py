"""`harness breaks update`: what people decide about a break (SPEC 25.4).

Only a run resolves a break. Accepting one is a decision of the business: it needs the roles that
the approval matrix asks for an accepted difference, and never comes from an agent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, get_args

from pydantic import ValidationError

from harness.core.artifacts.breaks import Break, BreakStatus, RootCause
from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.governance import ArtifactType
from harness.core.governance.gate import open_forge
from harness.core.governance.judge import domain_of
from harness.core.governance.model import Governance, load_governance
from harness.core.governance.rules import is_agent, needed
from harness.core.project import Project
from harness.core.recon.breaks import latest, open_store, stamp
from harness.core.recon.generate import catalog
from harness.core.recon.scope import migration_recons
from harness.errors import CheckFailedError, ConfigError

RULE: ArtifactType = "accepted_difference"


@dataclass(frozen=True, slots=True)
class Update:
    """What somebody wants to change."""

    by: str
    status: str | None = None
    root_cause: str | None = None
    owner: str | None = None
    resolution: str | None = None
    incident: str | None = None
    role: str | None = None


def update_break(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    env: str,
    name: str,
    item: Update,
    now: datetime,
) -> Break:
    """Add a record with the decision and return it."""
    store = open_store(project, config)
    current = latest(store.read(env)).get(name)
    if current is None:
        raise ConfigError(f"There is no break `{name}` in `{env}`. See: harness breaks list")
    _check(item)
    changed: dict[str, Any] = {
        key: value
        for key, value in (
            ("root_cause", item.root_cause),
            ("owner", item.owner),
            ("resolution", item.resolution),
            ("linked_incident", item.incident),
        )
        if value is not None
    }
    if item.status == "accepted":
        changed |= _accepted(project, config, environ, current, item, now)
    elif item.status is not None:
        if current.status in ("resolved", "accepted") and is_agent(item.by):
            raise CheckFailedError(f"An agent never undoes a break that is {current.status}.")
        if current.status == "resolved":
            raise CheckFailedError("Both sides agree now. Only a run that differs opens it again.")
        changed |= {"status": item.status, "accepted_by": [], "approvals": []}
    elif item.resolution is not None or item.root_cause is not None:
        if current.status == "accepted":
            raise CheckFailedError(
                "Somebody accepted the break for this reason. To change it, open the break again "
                "with --status investigating."
            )
        changed["approvals"] = []  # who said yes so far said it to another reason
    if not changed:
        raise ConfigError("Nothing to change. Name a status, cause, owner, resolution or incident.")
    try:
        record = Break.model_validate({**current.model_dump(mode="json"), **changed})
    except ValidationError as error:
        first = error.errors(include_url=False)[0]
        raise ConfigError(f"`{first['loc'][0]}`: {first['msg']}.") from error
    store.append(env, [record.model_dump(mode="json")])
    return record


def _check(item: Update) -> None:
    statuses, causes = get_args(BreakStatus.__value__), get_args(RootCause.__value__)
    if item.status is not None and item.status not in statuses:
        raise ConfigError(f"`{item.status}` is no status. Statuses: {', '.join(statuses)}.")
    if item.root_cause is not None and item.root_cause not in causes:
        raise ConfigError(f"`{item.root_cause}` is no root cause. Causes: {', '.join(causes)}.")
    if item.status == "resolved":
        raise CheckFailedError(
            "Only a run resolves a break. Fix the data and run: harness recon run"
        )
    if item.status != "accepted" and item.role is not None:
        raise ConfigError("--role belongs to --status accepted.")


def _accepted(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    current: Break,
    item: Update,
    now: datetime,
) -> dict[str, Any]:
    """Return the acceptance, or the approvals so far while a role is missing."""
    if is_agent(item.by):
        raise CheckFailedError("An agent never accepts a break. A human runs this command.")
    if current.status in ("resolved", "accepted"):
        raise CheckFailedError(f"The break is {current.status} already.")
    if not item.role:
        raise ConfigError("Accepting a break needs --role, such as data_owner.")
    if not (item.resolution or "").strip():
        raise ConfigError("Accepting a break needs --resolution with the reason.")
    governance = load_governance(project)
    rule = governance.matrix.artifacts.get(RULE)
    if rule is None:
        raise ConfigError(f"governance/approval_matrix.yaml has no rule for `{RULE}`.")
    need = needed(rule, regulatory=_regulatory(project, current.recon_id))
    if item.role not in need.roles:
        raise CheckFailedError(f"Role `{item.role}` cannot accept it: {', '.join(need.roles)}.")
    _check_holder(project, config, environ, governance, item, current)
    mine = {"role": item.role, "principal": item.by, "at": stamp(now)}
    # Who said yes so far said it to the reason in the record.
    earlier = current.approvals if item.resolution == current.resolution else []
    said = [one.model_dump(mode="json") for one in earlier if one.role != item.role]
    said.append(mine)
    if need.missing({str(one["role"]) for one in said}):
        return {"approvals": said}
    return {"status": "accepted", "accepted_by": said, "approvals": []}


def _check_holder(
    project: Project,
    config: ProjectConfig,
    environ: Mapping[str, str],
    governance: Governance,
    item: Update,
    current: Break,
) -> None:
    """Refuse a person who does not hold the role."""
    if governance.profile == "solo":
        if item.by != governance.solo_principal():
            raise CheckFailedError(
                f"`{item.by}` is not the principal of this `solo` project "
                f"({governance.solo_principal()})."
            )
        return
    login = governance.login_of(item.by)
    if login is None:
        raise CheckFailedError(f"governance/principals.yaml does not know `{item.by}`.")
    domains = _domains(project, config, current.recon_id) or {""}  # unknown: the common groups
    owners = [
        owner
        for domain in sorted(domains)
        for owner in governance.owners(str(item.role), domain, strict=True)
    ]
    if f"@{login}" in owners:
        return
    reader = open_forge(config, environ)
    if reader is None or not any(reader.holds(owner, login) for owner in owners):
        raise CheckFailedError(
            f"`{login}` is not in {', '.join(owners) or 'any owner'} of role `{item.role}`."
        )


def _domains(project: Project, config: ProjectConfig, recon: str) -> set[str]:
    """Return the domains of the migrations that use a recon, else that of its contract."""
    used = {
        domain
        for manifest in project.of("manifest")
        if recon in migration_recons(project, manifest) and (domain := domain_of(manifest))
    }
    if used:
        return used
    contracts = project.by_id("contract")
    try:
        spec = catalog(project, config).get(recon)
    except ConfigError:
        return set()
    for ref in (spec.right.ref, spec.left.ref):
        if ref in contracts:
            return {str(contracts[ref].data.get("domain") or "")}
    return set()


def _regulatory(project: Project, recon: str) -> bool:
    return any(
        manifest.data.get("regulatory") is True and recon in migration_recons(project, manifest)
        for manifest in project.of("manifest")
    )
