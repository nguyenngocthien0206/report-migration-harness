"""`harness guard`: no change to an approved oracle without approval (SPEC 16.4, D-014)."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from harness.core.artifacts.migration import STATES
from harness.core.git import changed_files, merge_base, project_at, resolve
from harness.core.governance.guarding import signoff_findings
from harness.core.governance.judge import is_regression
from harness.core.governance.solo import ALLOWED_SIGNERS
from harness.core.layout import path_regex
from harness.core.modes import is_build, setting
from harness.core.packs.formula import formula_findings
from harness.core.project import Project, files_of, find
from harness.core.protection import (
    AGENT_READ_ONLY,
    APPROVED_ON_BASE,
    CHECK_BLOCKS,
    HARNESS_ONLY,
    INPUT_BLOCKS,
    MANIFEST_BLOCKS,
    ORACLE_FOLDERS,
    OWNER_ONLY,
    closed_folders,
    drafts,
    main_state,
    matching,
    protected_by_state,
    reached,
    reserved_ids,
)
from harness.core.recon.guarding import override_findings
from harness.core.refdata.guarding import changed_tables, refdata_findings
from harness.core.standards.breaking import breaking_findings
from harness.errors import ConfigError
from harness.interfaces import Finding

LABEL = "oracle-change-approved"
HINT = f"Undo the change, or ask the owner to approve it with the label `{LABEL}`."
HUMAN_ONLY = ("docs/SPEC.md", "docs/DECISIONS.md")
# Folders whose files are protected by the state of a migration.
STATE_FOLDERS = ("catalog/contracts/", "ingestion/", "reconciliations/", "transforms/staging/")
MANIFEST = path_regex("migrations/*/migration.yaml")


@dataclass(frozen=True, slots=True)
class GuardReport:
    """What changed since the base, and which changes need an approval."""

    base: str
    approved: bool
    changed: tuple[str, ...]
    findings: tuple[Finding, ...]

    @property
    def passed(self) -> bool:
        """Tell whether there is no error."""
        return not any(finding.severity == "error" for finding in self.findings)


# Changes of a branch (CI)


def check_changes(
    root: Path,
    base: str,
    labels: Sequence[str] = (),
    env: Mapping[str, str] | None = None,
    changed: Sequence[str] | None = None,
) -> GuardReport:
    """Check every change since the base. What is protected is decided by the base alone.

    `changed` names the files that differ, for a caller that does not believe `git diff`.

    The label approves oracle changes. It never approves a sign-off finding or a formula change
    without a major version (PCK-003), a breaking contract change without one (CON-012), or a
    change of reference data that its steward did not approve (RDM-001).
    """
    root = Path(os.path.realpath(root))
    commit = merge_base(root, base)
    before, after = project_at(root, commit), Project.load(root)
    changed = changed_files(root, commit) if changed is None else changed
    protected = _approved_files(before)
    closed = closed_folders(before)
    reserved = reserved_ids(before)
    approved = LABEL in labels
    tables = changed_tables(before, after, changed)
    stewarded = {path for files in tables.values() for path in files}
    variables = os.environ if env is None else env
    findings: list[Finding] = []
    for path in changed:
        if MANIFEST.match(path):
            findings.extend(_check_manifest(before, after, path, changed))
        reason = protected.get(path) or _closed(path, closed)
        if reason and path not in stewarded:  # `refdata_findings` checks those
            findings.append(_finding("guard/oracle", path, f"Approved file changed. {reason}"))
        else:
            findings.extend(_check_id(after, path, reserved))
    known = {finding.location.partition(":")[0] for finding in findings}
    others = [path for path in changed if path not in known]
    findings.extend(override_findings(root, before, after, others, variables, HINT))
    if approved:
        findings = [replace(finding, severity="warning") for finding in findings]
    for path in changed:
        if path.startswith("build/") and os.path.lexists(root / path):
            message = f"Rendered file is committed. {HARNESS_ONLY['build/**']}"
            findings.append(_finding("guard/generated", path, message, "Remove it from Git."))
    findings.extend(formula_findings(before, after, changed))
    findings.extend(breaking_findings(before, after, changed))
    findings.extend(refdata_findings(root, commit, before, after, tables, variables))
    findings.extend(signoff_findings(root, commit, before, after, changed, variables))
    return GuardReport(commit, approved, tuple(changed), tuple(findings))


def _finding(rule: str, location: str, message: str, hint: str = HINT) -> Finding:
    return Finding(rule=rule, severity="error", message=message, hint=hint, location=location)


def _closed(path: str, closed: Mapping[str, str]) -> str | None:
    return next((reason for folder, reason in closed.items() if path.startswith(folder)), None)


def _check_id(
    after: Project, path: str, reserved: Mapping[tuple[str, str], set[str]]
) -> Iterator[Finding]:
    """Refuse a file that takes the id of something approved."""
    artifact = after.artifacts.get(path)
    name = artifact.data.get("id") if artifact else None
    if artifact is None or not isinstance(name, str):
        return
    owners = reserved.get((artifact.kind, name))
    if owners is not None and path not in owners:
        what = f"`{min(owners)}`" if owners else "a generated reconciliation"
        message = f"The id `{name}` is approved for {what}. This file would replace it."
        line = artifact.document.line(("id",)) if artifact.document else None
        yield _finding("guard/oracle", f"{path}:{line}" if line else path, message)


def _approved_files(project: Project) -> dict[str, str]:
    """Return what is protected in a commit of the base branch, with the reason."""
    found = protected_by_state(project)
    writable = drafts(project)
    for path in project.files:
        reason = matching(path, APPROVED_ON_BASE)
        if reason and path not in writable and not path.endswith("/.gitkeep"):
            found.setdefault(path, reason)
    return found


def _check_manifest(
    before: Project, after: Project, path: str, changed: Sequence[str]
) -> Iterator[Finding]:
    """Compare the protected blocks of a manifest and its history."""
    old = before.artifacts.get(path)
    if old is None:
        return
    state = main_state(old.data)
    new = after.artifacts.get(path)
    if new is None or new.error is not None:
        if state != "inventoried":
            message = "The manifest of a running migration was removed, moved or broken."
            yield _finding("guard/oracle", path, message)
        return
    document = new.document

    def line(*where: str | int) -> str:
        number = document.line(where) if document else None
        return f"{path}:{number}" if number else path

    for block, since in {**MANIFEST_BLOCKS, **INPUT_BLOCKS, **CHECK_BLOCKS}.items():
        if state is not None and not reached(state, since):
            continue
        if _values(old.data, block) != _values(new.data, block):
            message = f"The block `{block}` is approved, but it changed."
            yield _finding("guard/oracle", line(*block.split(".")), message)
    history, now = old.data.get("history"), new.data.get("history")
    if isinstance(history, list) and (
        not isinstance(now, list) or _typed(now[: len(history)]) != _typed(history)
    ):
        message = "`history` is append-only, but an earlier entry changed."
        yield _finding("guard/history", line("history"), message)
    elif state is not None and _moved_back(
        state,
        new.data,
        len(history or ()),
        lambda entry: is_regression(after, new, entry, before, changed),
    ):
        message = f"The migration moves back from `{state}`, which opens approved files."
        yield _finding("guard/history", line("status"), message)


def _moved_back(
    state: str, data: dict[str, Any], known: int, allowed: Callable[[dict[str, Any]], bool]
) -> bool:
    """Tell whether any step since the base goes to an earlier state, other than an allowed one.

    A step back that `harness signoff check --apply` wrote for changed evidence is allowed.
    """
    history = data.get("history")
    steps = [
        entry
        for entry in (history[known:] if isinstance(history, list) else [])
        if isinstance(entry, dict) and entry.get("to") in STATES
    ]
    previous = state
    for entry in steps:
        if not reached(entry["to"], previous) and not allowed(entry):
            return True
        previous = entry["to"]
    # `status` counts too: it decides what is protected, even when the history disagrees.
    return not reached(main_state(data) or STATES[0], previous)


def _values(data: dict[str, Any], block: str) -> list[str]:
    values = [value for _, value in find(data, block)]
    if block == "transforms":
        staging = "transforms/staging/"
        values = [name for name in files_of(data, "transforms.*") if name.startswith(staging)]
    return [_typed(value) for value in values]


def _typed(value: Any) -> str:
    """Write a value so that `1`, `1.0` and `true` differ, which Python calls equal."""
    if isinstance(value, dict):
        return repr({key: _typed(value[key]) for key in sorted(value)})
    if isinstance(value, list):
        return repr([_typed(item) for item in value])
    return repr(value)


# One path, before an agent edits it (hooks)


def check_path(root: Path, path: str, env: Mapping[str, str]) -> str | None:
    """Return why an agent may not edit a path, or None when it may."""
    real_root = Path(os.path.realpath(root))
    for name in _names_inside(root, path):
        reason = _check_name(real_root, name, env)
        if reason:
            return reason
    return None


def _names_inside(root: Path, path: str) -> list[str]:
    """Return the path as written and with links resolved, relative to the project."""
    plain, real = root.absolute(), Path(os.path.realpath(root))
    written = os.path.normpath(plain / path)
    pairs = ((plain, written), (real, written), (real, os.path.realpath(written)))
    names = [os.path.relpath(target, base).replace(os.sep, "/") for base, target in pairs]
    return list(dict.fromkeys(name for name in names if name.split("/")[0] != ".."))


def _check_name(root: Path, name: str, env: Mapping[str, str]) -> str | None:
    if name in HUMAN_ONLY:
        if setting(root, "HARNESS_ALLOW_SPEC_EDIT", env) == "1":
            return None
        return "SPEC and DECISIONS change only when a human asks for it."
    if name == ALLOWED_SIGNERS:  # the trust root of `solo` sign-offs, in every mode (Q-046)
        return "The trusted sign-off keys change only by a human, in a commit signed with one."
    if is_build(root, env):
        return None
    reason = matching(name, {**HARNESS_ONLY, **OWNER_ONLY})
    if reason:
        return reason
    fixed = matching(name, {**APPROVED_ON_BASE, **AGENT_READ_ONLY})
    if not fixed and not name.startswith(STATE_FOLDERS):
        return None  # most files: no need to read the project
    working = Project.load(root)
    by_state = protected_by_state(working).get(name) or _closed(name, closed_folders(working))
    return by_state or _check_on_base(root, name, env)


def _check_on_base(root: Path, name: str, env: Mapping[str, str]) -> str | None:
    ref = setting(root, "HARNESS_BASE_REF", env) or "main"
    try:
        base = project_at(root, resolve(root, ref))
    except ConfigError:
        # Nobody can tell what is approved, so every oracle that exists counts as approved.
        rules = {**ORACLE_FOLDERS, **APPROVED_ON_BASE, **AGENT_READ_ONLY}
        if os.path.lexists(root / name) and matching(name, rules):
            return f"The base branch `{ref}` cannot be read, so this file counts as approved."
        return None
    reason = _approved_files(base).get(name) or _closed(name, closed_folders(base))
    if reason:
        return f"{reason} It is approved on `{ref}`."
    return matching(name, AGENT_READ_ONLY) if name in base.files else None
