"""Profile `solo`: a record counts once a commit signed with the sign-off key holds it (D-041)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from harness.core.artifacts.governance import Signoff
from harness.core.git import (
    Signature,
    changed_outside,
    has_local_changes,
    last_commit,
    show_file,
    signature,
)
from harness.core.governance.model import Governance
from harness.core.governance.rules import approving
from harness.core.project import Project
from harness.errors import ConfigError

ALLOWED_SIGNERS = "governance/allowed_signers"
SSH_FINGERPRINT = "SHA256:"  # `%GF` of an SSH key; GPG fingerprints are hex (REFERENCES)


def is_trusted(checked: Signature) -> bool:
    """Tell whether Git verified an SSH signature by a trusted key on the commit object."""
    return checked.status == "G" and checked.ssh and checked.key.startswith(SSH_FINGERPRINT)


def solo_problems(
    project: Project,
    governance: Governance,
    path: str,
    record: Signoff,
    signers: Path | None = None,
) -> list[str]:
    """Return why a `solo` record does not count yet.

    The record must be committed as it is, by a commit that Git verifies with SSH against the
    trusted keys, and whose signer is the one principal of the project. The trusted keys are
    `signers` when given (the guard passes the base branch's file), else
    `governance/allowed_signers` as HEAD holds it: a key added in the working tree trusts
    nothing (Q-046). A commit signed with any other key, an agent's included, does not count.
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
    try:
        if signers is None and has_local_changes(project.root, ALLOWED_SIGNERS):
            return [*found, f"`{ALLOWED_SIGNERS}` has changes that are not committed."]
        if has_local_changes(project.root, path):
            return [*found, f"`{path}` has changes that are not committed. Commit it signed."]
        commit = last_commit(project.root, path)
        if commit is None:
            return [*found, f"`{path}` is not committed. Commit it signed."]
        checked = _verify(project.root, commit, signers)
        later = changed_outside(project.root, commit, path)
    except ConfigError as error:
        return [*found, f"Git cannot check `{path}`: {error}"]
    if checked is None:
        return [*found, f"`{ALLOWED_SIGNERS}` is not committed: no key can sign a sign-off."]
    if not is_trusted(checked):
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
    if later:
        return [
            *found,
            f"Commits {', '.join(c[:12] for c in later)} also changed `{path}` and do not come "
            f"before the signed commit {commit[:12]}: a merge brought back an older record.",
        ]
    return found


def _verify(root: Path, commit: str, signers: Path | None) -> Signature | None:
    """Check a commit against the given keys, or the keys HEAD holds. None: no keys."""
    if signers is not None:
        return signature(root, commit, signers)
    content = show_file(root, "HEAD", ALLOWED_SIGNERS)
    if content is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        trusted = Path(folder) / "allowed_signers"
        trusted.write_bytes(content)
        return signature(root, commit, trusted)
