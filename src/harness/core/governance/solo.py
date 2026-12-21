"""Profile `solo`: a record counts once a commit signed with the sign-off key holds it (D-041)."""

from __future__ import annotations

from harness.core.artifacts.governance import Signoff
from harness.core.git import has_local_changes, last_commit, signature
from harness.core.governance.model import Governance
from harness.core.governance.rules import approving
from harness.core.project import Project
from harness.errors import ConfigError

ALLOWED_SIGNERS = "governance/allowed_signers"


def solo_problems(
    project: Project, governance: Governance, path: str, record: Signoff
) -> list[str]:
    """Return why a `solo` record does not count yet.

    The record must be committed as it is, by a commit that Git verifies against
    `governance/allowed_signers` and whose signer is the one principal of the project. A commit
    signed with any other key, the everyday key or an agent's included, does not count.
    """
    try:
        principal = governance.solo_principal()
    except ConfigError as error:
        return [str(error)]
    found = [
        f"`{item.principal}` approved, but the only principal of a `solo` project is `{principal}`."
        for item in approving(record)
        if item.principal != principal
    ]
    allowed = project.root / ALLOWED_SIGNERS
    if not allowed.is_file():
        return [*found, f"`{ALLOWED_SIGNERS}` is missing: no key can sign a sign-off."]
    try:
        if has_local_changes(project.root, path):
            return [*found, f"`{path}` has changes that are not committed. Commit it signed."]
        commit = last_commit(project.root, path)
        if commit is None:
            return [*found, f"`{path}` is not committed. Commit it signed."]
        checked = signature(project.root, commit, allowed.resolve())
    except ConfigError as error:
        return [*found, f"Git cannot check `{path}`: {error}"]
    if checked.status != "G":
        return [
            *found,
            f"Commit {commit[:12]} that last changed `{path}` is not signed by a key of "
            f"`{ALLOWED_SIGNERS}` (Git says `{checked.status}`).",
        ]
    if checked.signer != principal:
        return [
            *found,
            f"Commit {commit[:12]} is signed by `{checked.signer}`, not by `{principal}`.",
        ]
    return found
