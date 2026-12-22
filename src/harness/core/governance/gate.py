"""The sign-off check of the state machine, and the forge it reads (SPEC 9, 26)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime

from harness.core.artifacts.config import ProjectConfig
from harness.core.config import load_config
from harness.core.governance.forge import ForgeReader
from harness.core.governance.judge import DROPPED, Judge
from harness.core.governance.model import Governance, has_governance, load_governance
from harness.core.project import Artifact, Project
from harness.core.registry import load
from harness.errors import ConfigError

DEFAULT_API = "https://api.github.com"
TOKEN = "GITHUB_TOKEN"  # noqa: S105 - the name of a secret, not its value
# States behind a gate that need no record of their own: only a human enters them (Q-048).
NO_RECORD = ("ingestion_ready",)

type GateCheck = Callable[[Project, Artifact, str], str | None]


def open_forge(config: ProjectConfig | None, env: Mapping[str, str]) -> ForgeReader | None:
    """Return the forge of `bindings.approvals`, or None when the project names none.

    The repository comes from `GITHUB_REPOSITORY` (`owner/name`), the API from `GITHUB_API_URL`
    and the token from secret `GITHUB_TOKEN` of the secrets binding.
    """
    if config is None or config.bindings.approvals.forge is None:
        return None
    repository = env.get("GITHUB_REPOSITORY", "")
    if not repository:
        raise ConfigError("Set GITHUB_REPOSITORY (owner/name) so that reviews can be read.")
    names = config.bindings.approvals.default or ["git"]
    token = load("secrets", config.secrets.binding)(env).resolve(TOKEN)
    forge = load("approvals", names[0])(
        provider=config.bindings.approvals.forge,
        api_url=env.get("GITHUB_API_URL") or DEFAULT_API,
        repository=repository,
        token=token,
    )
    return ForgeReader(forge)


def project_judge(
    project: Project, env: Mapping[str, str], now: datetime, *, forge: bool = True
) -> Judge:
    """Return a judge of a project. The forge is opened only for profile `enterprise`."""
    governance: Governance = load_governance(project)
    reader = None
    if forge and governance.profile == "enterprise":
        reader = open_forge(load_config(project.root, env), env)
    return Judge(project, governance, now, reader)


def signoff_gate(to: str, env: Mapping[str, str], now: datetime) -> GateCheck:
    """Return the check that opens a gate in front of state `to` with a valid record."""

    def check(project: Project, manifest: Artifact, gate: str) -> str | None:
        if to in NO_RECORD:
            return None
        if not has_governance(project):
            return f"Gate {gate} needs a sign-off, and `governance/roles.yaml` is missing."
        try:
            judge = project_judge(project, env, now)
        except ConfigError as error:
            return f"Gate {gate} cannot be checked: {error}"
        verdict = judge.verdict(manifest, gate, lite=to == DROPPED)
        if verdict is None:
            return (
                f"Gate {gate} needs a sign-off record. Run `harness signoff request "
                f"{manifest.data.get('id')} {gate}`."
            )
        if not verdict.valid:
            return f"The sign-off of {gate} ({verdict.path}) does not count: " + " ".join(
                verdict.problems
            )
        return None

    return check
