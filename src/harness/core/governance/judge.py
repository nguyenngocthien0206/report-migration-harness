"""Judge sign-off records: status, validity, changed evidence and regressions (SPEC 26, 27.2)."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.governance import Signoff
from harness.core.artifacts.migration import STATES
from harness.core.git import project_at, show_file
from harness.core.governance.evidence import GATE_STATE, default_evidence, still_approved
from harness.core.governance.forge import ForgeReader, forge_problems, regulatory_problems
from harness.core.governance.model import Governance
from harness.core.governance.records import read_record, record_path
from harness.core.governance.rules import (
    Needed,
    agent_problems,
    approving,
    business_deadline,
    needed,
    open_conditions,
    parse_time,
    status_of,
)
from harness.core.governance.solo import solo_problems
from harness.core.project import Artifact, Project, texts
from harness.core.protection import main_state, reached
from harness.errors import CheckFailedError, HarnessError

GATE_ORDER = tuple(GATE_STATE)
DROPPED = "retire_without_migration"
LITE_ROLES = ("data_owner",)  # G6-lite (SPEC 9)
VALID = ("approved", "approved_with_open_conditions")


@dataclass(frozen=True)
class Verdict:
    """What the harness thinks of one record."""

    gate: str
    path: str
    status: str
    valid: bool
    problems: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()


@dataclass
class Judge:
    """Judges the records of a project. Forge answers are kept for one run."""

    project: Project
    governance: Governance
    now: datetime
    reader: ForgeReader | None = None
    signers: Path | None = None  # trusted keys of `solo`; default: as HEAD holds them
    _records: dict[tuple[str, str], Signoff | None] = field(default_factory=dict)
    _commits: dict[str, Project | None] = field(default_factory=dict)

    def record(self, manifest: Artifact, gate: str) -> Signoff | None:
        """Return a record, read once."""
        key = (manifest.path, gate)
        if key not in self._records:
            self._records[key] = read_record(self.project, manifest, gate)
        return self._records[key]

    def evidence_at(self, commit: str, manifest: Artifact, gate: str) -> list[str] | None:
        """Return the default evidence of a gate as a commit holds it, None if it cannot be read.

        A review saw this list, so a later deletion cannot shorten it (Q-047).
        """
        if commit not in self._commits:
            try:
                self._commits[commit] = project_at(self.project.root, commit)
            except HarnessError:
                self._commits[commit] = None
        then = self._commits[commit]
        found = then.artifacts.get(manifest.path) if then is not None else None
        if then is None or found is None or found.error is not None:
            return None
        files = set(then.files)
        return default_evidence(then, found, gate, exists=files.__contains__)

    def forget(self, manifest: Artifact, gate: str) -> None:
        """Read a record again next time, after it was written."""
        self._records.pop((manifest.path, gate), None)

    def verdict(self, manifest: Artifact, gate: str, *, lite: bool = False) -> Verdict | None:
        """Judge the record of a gate, None when there is none. `lite` is G6-lite."""
        path = record_path(manifest, gate)
        try:
            record = self.record(manifest, gate)
        except CheckFailedError as error:
            return Verdict(gate, path, "invalid", False, (str(error),))
        if record is None:
            return None
        need = self.urgent_need(record) or self.need(manifest, gate, lite=lite)
        changed = changed_evidence(self.project, record)
        status = status_of(record, need, changed)
        problems = [
            *agent_problems(record),
            *self._earlier_conditions(manifest, gate),
            *(
                f"The approval of `{item.principal}` is dated in the future ({item.at})."
                for item in record.approvals
                if parse_time(item.at) > self.now
            ),
        ]
        if status not in VALID:
            problems.insert(0, _status_problem(record, need, status, changed))
        problems.extend(uncovered(record, default_evidence(self.project, manifest, gate)))
        if record.governance_profile != self.governance.profile:
            problems.append(
                f"The record was made for profile `{record.governance_profile}`, the project is "
                f"`{self.governance.profile}`."
            )
        problems.extend(self._profile_problems(manifest, gate, path, record, need))
        return Verdict(gate, path, status, not problems, tuple(problems), tuple(changed))

    def need(self, manifest: Artifact, gate: str, *, lite: bool = False) -> Needed:
        """Return the roles a gate of this migration needs."""
        regulatory = manifest.data.get("regulatory") is True
        rule = self.governance.gate_rule(gate)
        return needed(rule, regulatory=regulatory, only=LITE_ROLES if lite else ())

    def urgent_need(self, record: Signoff) -> Needed | None:
        """Return what a break-glass record needs while its review is still in time (SGN-003)."""
        rules = self.governance.matrix.separation_of_duties.break_glass
        if not record.break_glass or rules is None:
            return None
        urgent = [item for item in approving(record) if item.role == rules.role]
        if not urgent:
            return None
        start = parse_time(urgent[0].at)
        if self.governance.profile == "enterprise":
            if self.reader is None:
                return None
            try:
                start = self.reader.approved_at(urgent[0]) or self.now
            except HarnessError:
                return None
        if start > self.now:
            return None
        deadline = business_deadline(start, rules.post_hoc_review_business_days)
        return Needed((str(rules.role),), ()) if self.now <= deadline else None

    def _earlier_conditions(self, manifest: Artifact, gate: str) -> Iterator[str]:
        for earlier in GATE_ORDER[: GATE_ORDER.index(gate)]:
            try:
                record = self.record(manifest, earlier)
            except CheckFailedError:
                continue
            for condition in open_conditions(record) if record else []:
                yield f"Condition `{condition}` of {earlier} is not closed."

    def _profile_problems(
        self, manifest: Artifact, gate: str, path: str, record: Signoff, need: Needed
    ) -> list[str]:
        if self.governance.profile == "solo":
            return solo_problems(self.project, self.governance, path, record, self.signers)
        found = forge_problems(
            self.governance,
            record,
            need,
            domain=domain_of(manifest),
            reader=self.reader,
            now=self.now,
            path=path,
            min_humans=1 if self.urgent_need(record) else None,
            snapshot=lambda commit, name: show_file(self.project.root, commit, name),
            reviewed=lambda commit: self.evidence_at(commit, manifest, gate),
        )
        if manifest.data.get("regulatory") is True:
            found.extend(regulatory_problems(self.governance, gate, record, self._other(manifest)))
        return found

    def _other(self, manifest: Artifact) -> Callable[[str], Signoff | None]:
        def read(gate: str) -> Signoff | None:
            try:
                return self.record(manifest, gate)
            except CheckFailedError:
                return None

        return read


def uncovered(record: Signoff, wanted: Collection[str]) -> list[str]:
    """Every approval covers the evidence the gate reviews now, so none can be dropped."""
    found = []
    for item in approving(record):
        missing = sorted(set(wanted) - {evidence.path for evidence in item.evidence})
        if missing:
            found.append(
                f"`{item.principal}` ({item.role}) did not approve evidence the gate needs: "
                f"{', '.join(missing)}."
            )
    return found


def changed_evidence(project: Project, record: Signoff) -> list[str]:
    """Return evidence files whose content is no longer what an approver saw."""
    found = {
        item.path
        for approval in record.approvals
        for item in approval.evidence
        if not still_approved(project, item.path, item.sha256)
    }
    return sorted(found)


def domain_of(manifest: Artifact) -> str | None:
    """Return the domain of a migration: the second part of its legacy contract name."""
    names = texts(manifest.data, "legacy.contract")
    parts = names[0].split(".") if names else []
    return parts[1] if len(parts) > 2 else None


def _status_problem(record: Signoff, need: Needed, status: str, changed: list[str]) -> str:
    if status == "invalidated":
        return f"Evidence changed after approval: {', '.join(changed)}."
    if status == "rejected":
        return "An approver rejected it."
    approved = {str(item.role) for item in record.approvals if item.decision != "reject"}
    return f"It still needs an approval by {', '.join(need.missing(approved))}."


# Regressions


@dataclass(frozen=True)
class Regression:
    """A migration that went past a gate whose evidence changed since."""

    migration: str
    gate: str
    current: str
    to: str
    changed: tuple[str, ...]


def regression_target(gate: str) -> str:
    """Return the state before the one a gate opens."""
    return STATES[STATES.index(GATE_STATE[gate]) - 1]


def regressions(judge: Judge, manifest: Artifact) -> list[Regression]:
    """Return the gates this migration passed whose evidence changed, earliest gate first."""
    current = main_state(manifest.data)
    if current is None or manifest.data.get("status") in ("retired", DROPPED):
        return []
    found = []
    for gate in GATE_ORDER:
        if not reached(current, GATE_STATE[gate]):
            break
        try:
            record = judge.record(manifest, gate)
        except CheckFailedError:
            continue
        changed = changed_evidence(judge.project, record) if record else []
        if changed:
            found.append(
                Regression(
                    str(manifest.data["id"]),
                    gate,
                    str(manifest.data["status"]),
                    regression_target(gate),
                    tuple(changed),
                )
            )
    return found


REGRESSION_NOTE = re.compile(r"^(G[1-6]) evidence changed: ")


def regression_note(gate: str, changed: Sequence[str]) -> str:
    """Return the note of a history entry that moves a migration back."""
    return f"{gate} evidence changed: {', '.join(changed)}"


def is_regression(
    project: Project,
    manifest: Artifact,
    entry: Mapping[str, Any],
    base: Project | None = None,
    changed: Collection[str] | None = None,
) -> bool:
    """Tell whether a history entry is a step back that `harness signoff check` may write.

    It is written by `harness`, goes to the state before a gate, and evidence of that gate's
    record changed. When the base branch holds the record, only that record decides, and only
    files `changed` in the diff count: a record edited on the branch proves nothing. Otherwise
    the record now decides. Any other step back stays a human's decision.
    """
    found = REGRESSION_NOTE.match(str(entry.get("note") or ""))
    if entry.get("by") != "harness" or found is None:
        return False
    gate = found[1]
    if entry.get("to") != regression_target(gate):
        return False
    approved = record_on(base, manifest, gate) if base is not None else None
    if approved is not None:
        moved = changed_evidence(project, approved)
        return bool(moved if changed is None else set(moved) & set(changed))
    try:
        record = read_record(project, manifest, gate)
    except CheckFailedError:
        return False
    return record is not None and bool(changed_evidence(project, record))


def record_on(base: Project, manifest: Artifact, gate: str) -> Signoff | None:
    """Return a record as the base branch holds it, None when it has none or it is broken."""
    found = base.artifacts.get(record_path(manifest, gate))
    if found is None or found.error is not None:
        return None
    try:
        return Signoff.model_validate(found.data)
    except ValidationError:
        return None
