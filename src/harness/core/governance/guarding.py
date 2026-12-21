"""Sign-off rules of `harness guard`: SGN-001, SGN-004, GOV-004 and the trust root (Q-046)."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

from harness.core.config import load_config
from harness.core.git import has_local_changes, last_commit, show_file, signature
from harness.core.governance.codeowners import PATH as CODEOWNERS
from harness.core.governance.codeowners import differs
from harness.core.governance.judge import Judge, regressions
from harness.core.governance.model import has_governance, load_governance
from harness.core.governance.records import record_path
from harness.core.governance.solo import ALLOWED_SIGNERS
from harness.core.governance.synthetic import problems as synthetic_problems
from harness.core.project import Project
from harness.errors import ConfigError, HarnessError
from harness.interfaces import Finding

SYNTHETIC = "Point every connection at `.local/` or a loopback host, or use `enterprise`."
REGRESS = "Run `harness signoff check --apply` to move back, then ask for a new sign-off."


def _error(rule: str, location: str, message: str, hint: str) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=location)


def signoff_findings(
    root: Path, base: str, after: Project, changed: Sequence[str], env: Mapping[str, str]
) -> Iterator[Finding]:
    """Yield the sign-off findings of a change. Nothing is checked without `roles.yaml`."""
    if not has_governance(after):
        return
    try:
        governance = load_governance(after)
    except (ConfigError, ValueError) as error:
        yield _error("SGN-001", "governance/", str(error), "Fix governance/.")
        return
    if governance.profile == "solo":
        try:
            config = load_config(root, env)
        except ConfigError as error:
            yield _error("SGN-004", "harness.yaml", str(error), "Fix harness.yaml.")
        else:
            for message in synthetic_problems(root, config, env):
                yield _error("SGN-004", "harness.yaml", message, SYNTHETIC)
    current = (root / CODEOWNERS).read_text("utf-8") if (root / CODEOWNERS).is_file() else None
    if differs(current, governance):
        yield _error(
            "GOV-004",
            CODEOWNERS,
            "CODEOWNERS is not the file generated from governance/roles.yaml.",
            "Run `harness governance codeowners`.",
        )
    yield from _changed_evidence(after, governance_judge(after), set(changed))
    if ALLOWED_SIGNERS in changed:
        yield from _signers_changed(root, base)


def governance_judge(project: Project) -> Judge:
    """Return a judge that reads files only: the guard never asks the forge."""
    return Judge(project, load_governance(project), datetime.now(UTC))


def _changed_evidence(project: Project, judge: Judge, changed: set[str]) -> Iterator[Finding]:
    """SGN-001: evidence a passed gate approved changed in this diff, and no step went back."""
    for manifest in project.of("manifest"):
        if manifest.error is not None:
            continue
        try:
            found = regressions(judge, manifest)
        except HarnessError:
            continue
        for item in found:
            paths = sorted(set(item.changed) & changed)
            if paths:
                yield _error(
                    "SGN-001",
                    record_path(manifest, item.gate),
                    f"{item.migration} passed {item.gate}, and its evidence changed: "
                    f"{', '.join(paths)}. The sign-off no longer counts.",
                    REGRESS,
                )


def _signers_changed(root: Path, base: str) -> Iterator[Finding]:
    """Q-046: a new trusted key is added by a commit that a key trusted on the base signed."""
    before = show_file(root, base, ALLOWED_SIGNERS)
    if before is None:
        return  # the first key: nothing on the base could vouch for it
    hint = "Commit the change with a sign-off key that the base branch already trusts."
    try:
        if has_local_changes(root, ALLOWED_SIGNERS):
            message = "The trusted sign-off keys changed and are not committed."
            yield _error("SGN-001", ALLOWED_SIGNERS, message, hint)
            return
        commit = last_commit(root, ALLOWED_SIGNERS)
        with tempfile.TemporaryDirectory() as folder:
            trusted = Path(folder) / "allowed_signers"
            trusted.write_bytes(before)
            checked = signature(root, commit, trusted) if commit else None
    except ConfigError as error:
        yield _error("SGN-001", ALLOWED_SIGNERS, f"Git cannot check the change: {error}", hint)
        return
    if checked is None or checked.status != "G":
        yield _error(
            "SGN-001",
            ALLOWED_SIGNERS,
            "The trusted sign-off keys changed in a commit that no key of the base branch signed.",
            hint,
        )
