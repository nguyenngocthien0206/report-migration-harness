"""Sign-off rules of `harness guard`: SGN-001, SGN-004, GOV-004 and the trust root (Q-046).

CI is where these rules hold (SPEC 16.4). What was approved is read from the base branch:
- a gate the base passed keeps its record and the evidence that record approved, unless the
  branch steps back below it; a change to that record may only close conditions, and the
  record must still count;
- a gate the branch passes needs a record that is valid now, with the keys the base trusts.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.core.artifacts.governance import Signoff
from harness.core.artifacts.migration import STATES
from harness.core.config import load_config
from harness.core.git import commits_since, has_local_changes, show_file, signature
from harness.core.governance.codeowners import PATH as CODEOWNERS
from harness.core.governance.codeowners import differs
from harness.core.governance.evidence import GATE_STATE
from harness.core.governance.forge import ForgeReader
from harness.core.governance.gate import open_forge
from harness.core.governance.judge import DROPPED, GATE_ORDER, Judge, changed_evidence, record_on
from harness.core.governance.model import Governance, has_governance, load_governance
from harness.core.governance.records import as_data, read_record, record_path
from harness.core.governance.solo import ALLOWED_SIGNERS, is_trusted
from harness.core.governance.synthetic import problems as synthetic_problems
from harness.core.project import Artifact, Project
from harness.core.protection import main_state, reached
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Finding

SYNTHETIC = "Point every connection at `.local/` or a loopback host, or use `enterprise`."
REGRESS = "Run `harness signoff check --apply` to move back, then ask for a new sign-off."
SIGN = "Request, record and commit the sign-off with `harness signoff` before the state changes."


def _error(rule: str, location: str, message: str, hint: str) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=location)


def signoff_findings(
    root: Path,
    base: str,
    before: Project,
    after: Project,
    changed: Sequence[str],
    env: Mapping[str, str],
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
    with tempfile.TemporaryDirectory() as folder:
        trusted = show_file(root, base, ALLOWED_SIGNERS)
        signers = Path(folder) / "allowed_signers"
        signers.write_bytes(trusted or b"")
        judge = Judge(after, governance, datetime.now(UTC), signers=signers)
        forge = _Forge(root, governance, env)
        for manifest in after.of("manifest"):
            if manifest.error is None and isinstance(manifest.data.get("id"), str):
                yield from _gates(judge, forge, before, manifest, set(changed), trusted)
        if ALLOWED_SIGNERS in changed and trusted is not None:
            yield from _signers_changed(root, base, signers)


class _Forge:
    """Opens the forge only when an `enterprise` record must be judged."""

    def __init__(self, root: Path, governance: Governance, env: Mapping[str, str]) -> None:
        self.root, self.governance, self.env = root, governance, env
        self.reader: ForgeReader | None = None
        self.error: str | None = None
        self._opened = False

    def open(self, judge: Judge) -> None:
        if self._opened or self.governance.profile != "enterprise":
            return
        self._opened = True
        try:
            self.reader = open_forge(load_config(self.root, self.env), self.env)
        except ConfigError as error:
            self.error = str(error)
        judge.reader = self.reader


def _gates(
    judge: Judge,
    forge: _Forge,
    before: Project,
    manifest: Artifact,
    changed: set[str],
    trusted: bytes | None,
) -> Iterator[Finding]:
    """Check every gate of one migration against the base."""
    old = before.artifacts.get(manifest.path)
    old_data: dict[str, Any] = old.data if old is not None and old.error is None else {}
    was, now = main_state(old_data), main_state(manifest.data)
    back = _lowest_step(old_data, manifest.data)
    for gate in GATE_ORDER:
        state = GATE_STATE[gate]
        stepped_back = back is not None and not reached(back, state)
        on_base = was is not None and reached(was, state)
        if on_base and not stepped_back:
            yield from _kept(judge.project, before, manifest, gate, changed)
            if record_path(manifest, gate) in changed:
                yield from _edited(judge, forge, before, manifest, gate, trusted)
        elif now is not None and reached(now, state):
            yield from _passed(judge, forge, manifest, gate, trusted, lite=False)
    if manifest.data.get("status") == DROPPED and old_data.get("status") != DROPPED:
        yield from _passed(judge, forge, manifest, "G6", trusted, lite=True)


def _lowest_step(old: dict[str, Any], new: dict[str, Any]) -> str | None:
    """Return the lowest main-path state a history entry of the branch goes to."""
    known = len(old.get("history") or [])
    entries = new.get("history") or []
    found = [e.get("to") for e in entries[known:] if isinstance(e, dict) and e.get("to") in STATES]
    return min(found, key=STATES.index) if found else None


def _kept(
    project: Project, before: Project, manifest: Artifact, gate: str, changed: set[str]
) -> Iterator[Finding]:
    """A gate the base passed: its record stays, and what it approved stays as it was."""
    approved = record_on(before, manifest, gate)
    if approved is None:
        return  # passed on the base without a readable record: nothing to compare with
    path = record_path(manifest, gate)
    try:
        now = read_record(project, manifest, gate)
    except CheckFailedError as error:
        now, broken = None, str(error)
    else:
        broken = f"{path} was removed."
    if now is None:
        message = f"{manifest.data['id']} passed {gate} on the base. {broken}"
        yield _error("SGN-001", path, message, "Restore the record from the base branch.")
        return
    paths = sorted(set(changed_evidence(project, approved)) & changed)
    if paths:
        yield _error(
            "SGN-001",
            path,
            f"{manifest.data['id']} passed {gate}, and its evidence changed: "
            f"{', '.join(paths)}. The sign-off no longer counts.",
            REGRESS,
        )


def _edited(
    judge: Judge,
    forge: _Forge,
    before: Project,
    manifest: Artifact,
    gate: str,
    trusted: bytes | None,
) -> Iterator[Finding]:
    """A changed record of a gate the base passed: it only closes conditions, and still counts.

    Otherwise an unsigned edit could drop a condition or rewrite the decisions (SPEC 27.2).
    """
    approved = record_on(before, manifest, gate)
    try:
        now = read_record(judge.project, manifest, gate)
    except CheckFailedError:
        return  # reported by `_kept`
    if approved is None or now is None:
        return
    path, name = record_path(manifest, gate), manifest.data["id"]
    if not closes_only(approved, now):
        message = (
            f"{name} passed {gate} on the base; its record may only close conditions, but other "
            "fields changed."
        )
        yield _error("SGN-001", path, message, "Restore the record from the base branch.")
    lite = gate == "G6" and manifest.data.get("status") == DROPPED
    yield from _passed(judge, forge, manifest, gate, trusted, lite=lite)


def closes_only(old: Signoff, new: Signoff) -> bool:
    """Tell whether a record differs from the old one only by closed conditions and status."""

    def without_closing(record: Signoff, closed: dict[str, str]) -> dict[str, Any]:
        data = as_data(record)
        data.pop("status", None)
        for approval in data["approvals"]:
            for condition in approval["conditions"]:
                closed.setdefault(condition["id"], condition["closed_at"])
                condition["closed_at"] = None
        return data

    was: dict[str, str] = {}
    is_now: dict[str, str] = {}
    if without_closing(old, was) != without_closing(new, is_now):
        return False
    return all(is_now.get(key) == value for key, value in was.items() if value is not None)


def _passed(
    judge: Judge,
    forge: _Forge,
    manifest: Artifact,
    gate: str,
    trusted: bytes | None,
    *,
    lite: bool,
) -> Iterator[Finding]:
    """A gate the branch passes: its record must be valid now."""
    path, name = record_path(manifest, gate), manifest.data["id"]
    if judge.governance.profile == "solo" and trusted is None:
        message = f"{name} passes {gate}, but the base branch trusts no sign-off key yet."
        yield _error("SGN-001", path, message, f"Merge `{ALLOWED_SIGNERS}` first.")
        return
    forge.open(judge)
    verdict = judge.verdict(manifest, gate, lite=lite)
    if verdict is None:
        yield _error("SGN-001", path, f"{name} passes {gate} without a sign-off record.", SIGN)
    elif not verdict.valid:
        problems = list(verdict.problems)
        if forge.error:
            problems.append(f"The forge cannot be read: {forge.error}")
        message = f"{name} passes {gate}, but its sign-off does not count: " + " ".join(problems)
        yield _error("SGN-001", path, message, SIGN)


def _signers_changed(root: Path, base: str, trusted: Path) -> Iterator[Finding]:
    """Q-046: every commit that changes the trusted keys is signed by a key the base trusts."""
    hint = "Commit the change with a sign-off key that the base branch already trusts."
    try:
        if has_local_changes(root, ALLOWED_SIGNERS):
            message = "The trusted sign-off keys changed and are not committed."
            yield _error("SGN-001", ALLOWED_SIGNERS, message, hint)
            return
        commits = commits_since(root, base, ALLOWED_SIGNERS)
        checked = [(commit, signature(root, commit, trusted)) for commit in commits]
    except ConfigError as error:
        yield _error("SGN-001", ALLOWED_SIGNERS, f"Git cannot check the change: {error}", hint)
        return
    for commit, result in checked:
        if not is_trusted(result):
            yield _error(
                "SGN-001",
                ALLOWED_SIGNERS,
                f"Commit {commit[:12]} changes the trusted sign-off keys, and no key of the base "
                "branch signed it.",
                hint,
            )
