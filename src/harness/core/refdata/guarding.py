"""Reference data in `harness guard`: a change needs the approval of its steward (RDM-001)."""

from __future__ import annotations

import tempfile
from collections.abc import Collection, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path

from harness.core.config import load_config
from harness.core.git import show_file
from harness.core.governance.gate import open_forge
from harness.core.governance.model import has_governance, load_governance
from harness.core.governance.solo import ALLOWED_SIGNERS
from harness.core.project import Project
from harness.core.refdata.approval import judge, read_approval, record_path
from harness.core.refdata.data import refdata_files, refdata_named
from harness.core.refdata.lineage import unlike_impact
from harness.core.refdata.versions import digest_of, files_at
from harness.errors import ConfigError, HarnessError
from harness.interfaces import Finding

FOLDERS = ("reference_data/", "catalog/contracts/reference/")
HINT = (
    "Run `harness refdata request {name}`; the steward runs `harness refdata approve` and commits "
    "the record. The label `oracle-change-approved` does not replace it."
)


def changed_tables(
    before: Project, after: Project, changed: Collection[str]
) -> dict[str, set[str]]:
    """Return the changed files of every table that the branch has, by the id of the table.

    Files of the two reference data folders count, and a `ref.` contract in any folder. So a spec
    that names another contract does not take it away from the rules that protect it. A deleted
    table is not here.
    """
    if not (has_governance(after) or has_governance(before)):
        return {}
    found = {}
    for name in sorted(after.ids("refdata")):
        files = {*refdata_files(before, name), *refdata_files(after, name)}
        for project in (before, after):
            if refdata_named(project, name) is not None:
                try:
                    files.add(record_path(project, name))
                except HarnessError:
                    continue  # an invalid spec: `harness lint` reports it
        own = {*_contracts(before, name), *_contracts(after, name)}
        mine = {p for p in files & set(changed) if p.startswith(FOLDERS) or p in own}
        if mine:
            found[name] = mine
    return found


def _contracts(project: Project, name: str) -> Iterator[str]:
    """The file that holds the reference contract of a table, wherever it is."""
    spec = refdata_named(project, name)
    contract = str(spec.data.get("contract")) if spec is not None else ""
    found = project.by_id("contract").get(contract)
    if found is not None and contract.startswith("ref."):
        yield found.path


def refdata_findings(
    root: Path,
    base: str,
    before: Project,
    after: Project,
    tables: Mapping[str, Collection[str]],
    env: Mapping[str, str],
) -> Iterator[Finding]:
    """Yield an error for every changed table without an approval of exactly this change."""
    if not tables:
        return
    try:
        governance = load_governance(after)
        config = load_config(root, env) if governance.profile == "enterprise" else None
        reader = open_forge(config, env) if config is not None else None
    except (ConfigError, ValueError) as error:
        for name in tables:
            yield _error(after, name, tables[name], f"its approval cannot be checked: {error}")
        return
    trusted = show_file(root, base, ALLOWED_SIGNERS)
    with tempfile.TemporaryDirectory() as folder:
        signers = Path(folder) / "allowed_signers"
        signers.write_bytes(trusted or b"")
        for name in tables:
            if governance.profile == "solo" and trusted is None:
                yield _error(
                    after, name, tables[name], "the base branch trusts no sign-off key yet"
                )
                continue
            verdict = judge(
                after, governance, name, now=datetime.now(UTC), reader=reader, signers=signers
            )
            problems = list(verdict.problems)
            if verdict.status not in ("missing", "invalid"):
                problems += _other_change(root, base, before, after, name)
            if problems:
                yield _error(after, name, tables[name], " ".join(problems))


def _other_change(
    root: Path, base: str, before: Project, after: Project, name: str
) -> Iterator[str]:
    """The record approves the way from the version of the base to the version of the branch."""
    record = read_approval(after, name)
    if record is None:
        return
    if record.change.from_ != digest_of(files_at(before, base, name)):
        yield "The approval started from another version than the one on the base branch."
    yield from unlike_impact(after, name, record)


def _error(project: Project, name: str, files: Collection[str], why: str) -> Finding:
    try:
        where = record_path(project, name)
    except HarnessError:
        found = refdata_named(project, name)
        where = found.path if found is not None else "reference_data/"
    return Finding(
        rule="RDM-001",
        severity="error",
        message=f"`{name}` changed ({', '.join(sorted(files))}), but its approval does not "
        f"count: {why}",
        hint=HINT.format(name=name),
        location=where,
    )
