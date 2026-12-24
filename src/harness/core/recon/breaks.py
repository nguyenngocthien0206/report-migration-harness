"""The life of a break: opened, seen again, resolved, reopened, accepted (SPEC 25.4)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.breaks import Break
from harness.core.artifacts.config import ProjectConfig
from harness.core.artifacts.governance import ChangePolicy
from harness.core.governance.rules import parse_time
from harness.core.project import Project
from harness.core.recon.model import Line, Result
from harness.core.registry import load
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import BreakStoreBinding

POLICY = "governance/policies/change.yaml"
ACTIVE = ("open", "investigating", "explained")  # nobody settled them yet
TIED_OUT = "Both sides agree again."


@dataclass(slots=True)
class Changes:
    """What one run did to the store."""

    opened: list[str] = field(default_factory=list)
    reopened: list[str] = field(default_factory=list)
    seen: list[str] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)

    def as_mapping(self) -> dict[str, list[str]]:
        """Return the changes for JSON."""
        return {
            "opened": sorted(self.opened),
            "reopened": sorted(self.reopened),
            "seen": sorted(self.seen),
            "resolved": sorted(self.resolved),
        }


def open_store(project: Project, config: ProjectConfig) -> BreakStoreBinding:
    """Return the break store that `harness.yaml` prefers."""
    names = config.bindings.break_store.default
    if not names:
        raise ConfigError("harness.yaml names no `break_store` binding.")
    store: BreakStoreBinding = load("break_store", names[0])(project.root)
    return store


def break_id(recon: str, env: str, line: Line) -> str:
    """Return the id of a break: the same recon, partition and measure give the same one."""
    where = [recon, env, sorted(line.partition, key=lambda item: item[0]), line.measure]
    digest = hashlib.sha256(json.dumps(where, ensure_ascii=False).encode()).hexdigest()
    return f"brk-{digest[:12]}"


def latest(records: Iterable[Mapping[str, Any]]) -> dict[str, Break]:
    """Return the current state of every break: its last record."""
    found: dict[str, Break] = {}
    for record in records:
        found[str(record["id"])] = _parsed(record)
    return found


def _parsed(record: Mapping[str, Any]) -> Break:
    try:
        return Break.model_validate(record)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise CheckFailedError(
            f"The break `{record.get('id')}` in the store is not valid: `{where}`: {first['msg']}."
        ) from error


def stamp(now: datetime) -> str:
    """Return a time as the store writes it, in UTC."""
    return now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_results(
    store: BreakStoreBinding, env: str, results: Sequence[Result], now: datetime
) -> Changes:
    """Bring the store in line with a run: open, repeat, reopen and resolve breaks."""
    known = latest(store.read(env))
    changes, records, at = Changes(), [], stamp(now)
    for result in results:
        failed = {break_id(result.id, env, line): line for line in result.failed}
        for name, line in failed.items():
            records.append(_seen(name, env, result, line, known.get(name), at, changes))
        for name, item in sorted(known.items()):
            if item.recon_id == result.id and item.status != "resolved" and name not in failed:
                closed = {"status": "resolved", "resolution": item.resolution or TIED_OUT}
                records.append(item.model_copy(update=closed))
                changes.resolved.append(name)
    store.append(env, [item.model_dump(mode="json") for item in records])
    return changes


def _seen(
    name: str, env: str, result: Result, line: Line, old: Break | None, at: str, changes: Changes
) -> Break:
    values: dict[str, Any] = {
        "severity": result.severity,
        "left": line.shown(line.left),
        "right": line.shown(line.right),
        "diff": line.shown(line.diff),
        "unexplained": line.shown(line.unexplained),
        "fingerprint": line.fingerprint,
        "last_seen": at,
        "detail": line.detail,
    }
    if old is None:
        changes.opened.append(name)
        return Break(
            id=name,
            recon_id=result.id,
            env=env,
            partition=line.place,
            measure=line.measure,
            first_seen=at,
            opened_at=at,
            occurrences=1,
            status="open",
            root_cause=line.root_cause,  # type: ignore[arg-type]
            owner=result.owner,
            **values,
        )
    values["occurrences"] = old.occurrences + 1
    if old.status == "resolved" or (old.status == "accepted" and _worse(old, line)):
        changes.reopened.append(name)
        values |= {"status": "open", "opened_at": at, "root_cause": line.root_cause}
        values |= {"resolution": None, "accepted_by": [], "approvals": []}
    else:
        changes.seen.append(name)
        values["root_cause"] = old.root_cause or line.root_cause
        if old.approvals and old.fingerprint != line.fingerprint:
            values["approvals"] = []  # they said yes to another difference
    return old.model_copy(update=values)


def _worse(old: Break, line: Line) -> bool:
    """Tell whether an accepted difference grew or changed sides, or cannot be measured."""
    if old.fingerprint == line.fingerprint:
        return False
    if line.masked or line.unexplained is None or line.left is None or line.right is None:
        return True
    try:
        before = Decimal(old.unexplained or "")
        return line.unexplained * before < 0 or abs(line.unexplained) > abs(before)
    except InvalidOperation:
        return True


def break_sla(project: Project) -> dict[str, int]:
    """Return the hours to settle a break by severity, nothing without a change policy."""
    policy = project.artifacts.get(POLICY)
    if policy is None:
        return {}
    try:
        return ChangePolicy.model_validate(policy.data).break_sla_hours.model_dump()
    except ValidationError as error:
        raise ConfigError(f"{POLICY} is not valid. Run: harness lint") from error


def due_at(item: Break, sla: Mapping[str, int]) -> datetime | None:
    """Return when a break must be settled. A settled one has no deadline."""
    if item.status not in ACTIVE or item.severity not in sla:
        return None
    return parse_time(item.opened_at) + timedelta(hours=sla[item.severity])


def as_listed(item: Break, sla: Mapping[str, int], now: datetime) -> dict[str, Any]:
    """Return a break for JSON, with its deadline."""
    due = due_at(item, sla)
    return {
        **item.model_dump(mode="json"),
        "due_at": stamp(due) if due else None,
        "overdue": due is not None and now > due,
    }


def open_critical(store: BreakStoreBinding, recons: Iterable[str]) -> list[Break]:
    """Return the critical breaks of some reconciliations that nobody settled, in any env."""
    wanted = set(recons)
    return [
        item
        for env in store.environments()
        for item in latest(store.read(env)).values()
        if item.recon_id in wanted and item.severity == "critical" and item.status in ACTIVE
    ]
