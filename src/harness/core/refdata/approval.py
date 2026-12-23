"""The approval of a change of reference data: request, approve and judge (SPEC 33.2, D-041).

The record `reference_data/<domain>/<name>.approval.yaml` names the version before and after the
change, and what moved. It counts under the rules of a gate sign-off: in `solo` once a commit
signed with the sign-off key holds it, in `enterprise` with reviews on the forge.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.governance import RefdataApproval, RefdataImpact
from harness.core.git import project_at, show_file
from harness.core.governance.deciding import (
    Decision,
    check_choice,
    check_person,
    condition_rows,
    forge_approval,
)
from harness.core.governance.evidence import digest, hashes
from harness.core.governance.forge import COMMIT, ForgeReader, forge_problems
from harness.core.governance.model import Governance
from harness.core.governance.records import stamp
from harness.core.governance.rules import (
    Needed,
    agent_problems,
    approving,
    needed,
    parse_time,
    status_of,
)
from harness.core.governance.solo import solo_problems
from harness.core.loading import decode, parse_yaml, read_text
from harness.core.project import Project
from harness.core.refdata.data import linked_files, read_spec, refdata_files, refdata_named
from harness.core.refdata.impact import Impact
from harness.core.refdata.lineage import unlike_impact
from harness.core.refdata.report import impact_block
from harness.core.refdata.versions import digest_of, files_at, files_now
from harness.core.writing import parsed, to_yaml, write_text
from harness.errors import CheckFailedError, ConfigError, HarnessError

HEADER = "written by harness refdata; approvers add to it with `harness refdata approve`"
VALID = ("approved", "approved_with_open_conditions")
SPEC_ENDING = ".refdata.yaml"


def record_path(project: Project, name: str) -> str:
    """Return where the approval of a table lives: next to its spec."""
    _, artifact = read_spec(project, name)
    return f"{artifact.path.removesuffix(SPEC_ENDING)}.approval.yaml"


def domain_of(name: str) -> str:
    """Return the domain whose people approve: the one of the id, so moving a file changes none."""
    return name.split(".")[1]


def read_approval(project: Project, name: str) -> RefdataApproval | None:
    """Return the record of a table, None when there is none, or explain what is wrong with it."""
    path = record_path(project, name)
    file = project.root / path
    if not file.is_file():
        return None
    try:
        record = RefdataApproval.model_validate(parsed(read_text(file)))
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise CheckFailedError(f"{path}: `{where}` {first['msg']}.") from error
    except HarnessError as error:
        raise CheckFailedError(f"{path} cannot be read: {error}") from error
    if record.refdata != name:
        raise CheckFailedError(f"{path} is the approval of `{record.refdata}`, not of `{name}`.")
    return record


def need_of(
    project: Project, governance: Governance, name: str, *, control_figures: bool
) -> Needed:
    """Return who approves: the roles of the approval matrix and those of the spec together."""
    spec, artifact = read_spec(project, name)
    rules = [needed(spec.approval, regulatory=False, control_figures=control_figures)]
    if (rule := governance.matrix.artifacts.get("reference_data")) is not None:
        rules.insert(0, needed(rule, regulatory=False, control_figures=control_figures))
    choices = [rule.any_of for rule in rules if rule.any_of]
    # One role must satisfy both lists, so an approval by it is enough for the matrix and the spec.
    either = tuple(role for role in choices[0] if role in choices[-1]) if choices else ()
    if choices and not either:
        raise ConfigError(
            f"{artifact.path}: `approval.any_of` shares no role with `reference_data` of "
            "governance/approval_matrix.yaml, so nobody could approve a change."
        )
    return Needed(tuple(dict.fromkeys(role for rule in rules for role in rule.all_of)), either)


# Request


def request(
    project: Project, governance: Governance, impact: Impact, now: datetime
) -> tuple[str, RefdataApproval]:
    """Write a draft record for the change that an impact was computed for."""
    name = impact.refdata
    path = record_path(project, name)
    before = project_at(project.root, impact.base)
    change = {
        "from": digest_of(files_at(before, impact.base, name)),
        "to": digest_of(files_now(project, name)),
    }
    if change["from"] == change["to"]:
        raise CheckFailedError(f"`{name}` is the same as on the base. There is nothing to approve.")
    try:
        existing = read_approval(project, name)
    except CheckFailedError:
        existing = None  # a broken record may be replaced
    if (
        existing is not None
        and existing.approvals
        and existing.status != "rejected"
        and existing.change.model_dump(by_alias=True) == change
    ):
        raise CheckFailedError(
            f"{path} holds approvals of this change already. Add to them with "
            "`harness refdata approve`."
        )
    data = {
        "refdata": name,
        "governance_profile": governance.profile,
        "requested_at": stamp(now),
        "change": change,
        "impact": impact_block(impact),
        "approvals": [],
        "status": "pending",
    }
    return path, _write(project, path, data)


def _write(project: Project, path: str, data: dict[str, Any]) -> RefdataApproval:
    try:
        record = RefdataApproval.model_validate(data)
    except ValidationError as error:
        raise ConfigError(
            f"{path}: the record would be invalid: {error.errors()[0]['msg']}"
        ) from error
    write_text(project.root / path, to_yaml(data, HEADER))
    return record


# Approve


def approve(
    project: Project,
    governance: Governance,
    name: str,
    item: Decision,
    now: datetime,
    reader: ForgeReader | None = None,
    again: Callable[[datetime], Impact] | None = None,
) -> Verdict:
    """Add one decision to a requested record and judge it.

    `again` computes the impact for a time of run. An agent may have written the draft, so with it
    a record counts only when its numbers come out once more.
    """
    path = record_path(project, name)
    check_choice(item)
    record = read_approval(project, name)
    if record is None:
        raise CheckFailedError(f"{path} does not exist. Run: harness refdata request {name}")
    if record.change.to != digest_of(files_now(project, name)):
        raise CheckFailedError(
            f"`{name}` changed since the request, so its impact is out of date. "
            f"Run: harness refdata request {name}"
        )
    need = need_of(project, governance, name, control_figures=record.impact.control_figures_moved)
    if item.role not in need.roles:
        raise CheckFailedError(
            f"`{name}` is approved by {', '.join(need.roles)}, not by `{item.role}`."
        )
    if unseen := unlike_impact(project, name, record):
        raise CheckFailedError(f"{path}: {' '.join(unseen)} Run: harness refdata request {name}")
    domain = domain_of(name)
    check_person(governance, reader, item, domain)
    if again is not None and item.decision != "reject":
        _same_again(project, name, record, again(parse_time(record.requested_at)))
    data = _as_data(record)
    kept = [
        a for a in data["approvals"] if (a["role"], a["principal"]) != (item.role, item.principal)
    ]
    number = sum(len(approval["conditions"]) for approval in data["approvals"])
    entry: dict[str, Any] = {
        "role": item.role,
        "principal": item.principal,
        "at": stamp(now),
        "decision": item.decision,
        "conditions": condition_rows(item, "C", number),
        "evidence": hashes(project, refdata_files(project, name)),
    }
    if item.comment:
        entry["comment"] = item.comment
    if governance.profile == "enterprise":
        entry["forge_approval"] = forge_approval(
            governance, reader, item, domain, path=path, since=parse_time(record.requested_at)
        )
    data["approvals"] = [*kept, entry]
    updated = RefdataApproval.model_validate({**data, "status": "pending"})
    data["status"] = status_of(updated, need, _changed(project, updated))
    _write(project, path, data)
    return judge(project, governance, name, now=now, reader=reader)


def _same_again(project: Project, name: str, record: RefdataApproval, impact: Impact) -> None:
    """Refuse a record that another base or other data gave, or that somebody edited."""
    before = files_at(project_at(project.root, impact.base), impact.base, name)
    if record.change.from_ != digest_of(before):
        why = "The table on the base is another one than at the request."
    elif record.impact != RefdataImpact.model_validate(impact_block(impact)):
        why = "The impact computed now has other numbers than the record."
    else:
        return
    raise CheckFailedError(f"`{name}`: {why} Run: harness refdata request {name}")


def _as_data(record: RefdataApproval) -> dict[str, Any]:
    data: dict[str, Any] = record.model_dump(mode="json", by_alias=True)
    for approval in data["approvals"]:
        for key in ("forge_approval", "comment"):
            if approval.get(key) is None:
                approval.pop(key, None)
    return data


# Judge


@dataclass(frozen=True)
class Verdict:
    """What the harness thinks of the approval of one table."""

    refdata: str
    path: str
    status: str
    problems: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        """Tell whether the approval counts."""
        return not self.problems


def judge(
    project: Project,
    governance: Governance,
    name: str,
    *,
    now: datetime,
    reader: ForgeReader | None = None,
    signers: Path | None = None,
) -> Verdict:
    """Judge the record of a table against its files as they are now.

    Without data nobody can compute the totals again, so the numbers of the record are those that
    `harness refdata request` wrote and the approver saw. `signers` are the trusted keys of the
    base branch, for the guard.
    """
    found = refdata_named(project, name)
    path = found.path if found is not None else name
    try:
        path = record_path(project, name)
        if links := linked_files(project, name):
            problem = f"{', '.join(links)} is a link, so Git does not hold what it says."
            return Verdict(name, path, "invalid", (problem,))
        record = read_approval(project, name)
        if record is None:
            problem = f"{path} is missing. Run: harness refdata request {name}"
            return Verdict(name, path, "missing", (problem,))
        moved = record.impact.control_figures_moved
        need = need_of(project, governance, name, control_figures=moved)
    except HarnessError as error:
        return Verdict(name, path, "invalid", (str(error),))
    changed = _changed(project, record)
    problems = []
    if record.change.to != digest_of(files_now(project, name)):
        problems.append("The approval is for another version of the table.")
        changed = changed or [path]
    status = status_of(record, need, changed)
    if changed:
        problems.append(f"Changed after the approval or the request: {', '.join(changed)}.")
    elif status == "rejected":
        problems.append("An approver rejected it.")
    elif status not in VALID:
        missing = need.missing({str(item.role) for item in approving(record)})
        problems.append(f"It still needs an approval by {', '.join(missing)}.")
    problems += agent_problems(record)
    problems += _details(project, governance, name, record, now)
    if governance.profile == "solo":
        problems += solo_problems(project, governance, path, record, signers)
    else:
        problems += forge_problems(
            governance,
            record,
            need,
            domain=domain_of(name),
            reader=reader,
            now=now,
            path=path,
            min_humans=1,  # SPEC 33.2 asks for the steward; two humans are for gates (Q-102)
            snapshot=lambda commit, file: show_file(project.root, commit, file),
            reviewed=lambda commit: _files_seen(project.root, commit, name),
        )
        problems += _seen_impact(project, record, path, reader)
    return Verdict(name, path, status, tuple(dict.fromkeys(problems)))


def _changed(project: Project, record: RefdataApproval) -> list[str]:
    """Return the files that are no longer what an approver saw."""
    return sorted(
        {
            item.path
            for approval in record.approvals
            for item in approval.evidence
            if digest(project, item.path) != item.sha256
        }
    )


def _details(
    project: Project, governance: Governance, name: str, record: RefdataApproval, now: datetime
) -> list[str]:
    """Every approval covers all three files, is not from the future, and fits the profile."""
    found = []
    files = set(refdata_files(project, name))
    for item in approving(record):
        if missing := sorted(files - {evidence.path for evidence in item.evidence}):
            found.append(f"`{item.principal}` ({item.role}) did not approve {', '.join(missing)}.")
    for item in record.approvals:
        if parse_time(item.at) > now:
            found.append(f"The approval of `{item.principal}` is dated in the future ({item.at}).")
        if parse_time(item.at) < parse_time(record.requested_at):
            found.append(f"The approval of `{item.principal}` is older than the request.")
    if record.governance_profile != governance.profile:
        found.append(
            f"The record was made for profile `{record.governance_profile}`, the project is "
            f"`{governance.profile}`."
        )
    return found


def _files_seen(root: Path, commit: str, name: str) -> list[str] | None:
    try:
        return refdata_files(project_at(root, commit), name) or None
    except HarnessError:
        return None


def _seen_impact(
    project: Project, record: RefdataApproval, path: str, reader: ForgeReader | None
) -> list[str]:
    """The commit a review saw holds the same change and the same numbers as the record."""
    if reader is None:
        return []  # reported by `forge_problems`
    found = []
    for item in approving(record):
        try:
            review = reader.approving_review(item)
            if review is None or not COMMIT.fullmatch(review.commit_id):
                continue  # reported by `forge_problems`
            seen = show_file(project.root, review.commit_id, path)
            if seen is None:
                continue
            data = {**parse_yaml(decode(seen)).data, "approvals": [], "status": "pending"}
            then = RefdataApproval.model_validate(data)
        except (HarnessError, ValidationError, TypeError):
            same = False
        else:
            same = (then.change, then.impact) == (record.change, record.impact)
        if not same:
            found.append(
                f"`{item.principal}` ({item.role}): the commit that the review saw does not hold "
                "the change and the totals of the record."
            )
    return found


def names_of(project: Project, wanted: Sequence[str]) -> list[str]:
    """Return the tables named, or every one of the project."""
    for name in wanted:
        read_spec(project, name)
    return list(wanted) or sorted(project.ids("refdata"))
