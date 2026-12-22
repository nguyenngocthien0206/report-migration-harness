"""Roles, upstream ETL, complexity and recommendations of legacy objects (SPEC 6.1)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from functools import cached_property
from typing import Any, NamedTuple

from harness.core.inventory.estate import OVERLAP, PERIOD, Estate
from harness.core.inventory.workbooks import linked_to, recently_modified
from harness.core.oracle import text_digest
from harness.core.sql.tsql import ModuleFacts

__all__ = ["OVERLAP", "Advice", "Classifier", "complexity_of", "exports_of"]

NO_WORKBOOKS = "Workbooks are not scanned yet, so check them first."
NO_RECENT_WORKBOOK = f"No workbook that reads it was modified in {PERIOD} days."


class Advice(NamedTuple):
    """What to do with an object, and why."""

    recommendation: str
    reason: str


def complexity_of(facts: ModuleFacts, workbook_items: int = 0) -> dict[str, Any]:
    """Return the inputs of the complexity score, and the score."""
    features = sum(1 for found in facts.features.values() if found)
    size = facts.statements + facts.joins + workbook_items
    return {
        "statements": facts.statements,
        "joins": facts.joins,
        "procedural_features": features,
        "workbook_logic_items": workbook_items,
        "score": 0.5 * size + features,
    }


def _overlap(one: set[str], two: set[str]) -> float:
    return len(one & two) / len(one | two) if one | two else 0.0


class Classifier:
    """Looks at all objects together, because roles depend on who uses whom."""

    def __init__(
        self,
        estate: Estate,
        exports: frozenset[str] = frozenset(),
        workbooks: Sequence[Mapping[str, Any]] | None = None,
    ) -> None:
        """Read every object. `exports` are those that a person declared to be exports.

        `workbooks` are the entries of a workbook scan, with their links; None means that no
        workbook was scanned.
        """
        self.estate = estate
        self.facts = {name: estate.catalog.analyze(name) for name in estate.catalog.modules}
        self._exports = {name.lower() for name in exports}
        self.workbooks = workbooks

    @cached_property
    def as_of(self) -> dt.date:
        """Return the day the usage was read: its last run, or today when nobody knows."""
        days = [usage.last_on for usage in self.estate.usage.values() if usage.last_on]
        return dt.date.fromisoformat(max(days)) if days else dt.datetime.now(dt.UTC).date()

    def workbook_items(self, name: str) -> int:
        """Return the business logic items of the workbooks that read the object."""
        return sum(int(item["logic_items"]) for item in linked_to(self.workbooks or [], name))

    def _workbooks_say(self, name: str) -> Advice | None:
        """Return why an unused object stays: a workbook that reads it was modified lately."""
        if self.workbooks is None:
            return None
        linked = linked_to(self.workbooks, name)
        recent = recently_modified(linked, self.as_of, PERIOD)
        if not recent:
            unknown = [item for item in linked if not item.get("modified_on")]
            if unknown:  # SPEC 6.1 needs proof that no workbook changed lately
                return Advice(
                    "migrate",
                    f"No run in {PERIOD} days, but `{unknown[0]['file']}` reads it and does not "
                    "say when it was saved, so check it first.",
                )
            return None
        item = recent[0]
        return Advice(
            "migrate",
            f"No run in {PERIOD} days, but `{item['file']}` reads it and was modified on "
            f"{item['modified_on']}.",
        )

    def _quiet(self) -> str:
        return NO_WORKBOOKS if self.workbooks is None else NO_RECENT_WORKBOOK

    @cached_property
    def _writers(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for name, facts in self.facts.items():
            for table in facts.writes:
                found.setdefault(table.lower(), []).append(name)
        return found

    @cached_property
    def _used(self) -> set[str]:
        return {used for name, facts in self.facts.items() for used in facts.depends_on}

    def role(self, name: str) -> str:
        """Return `export`, `etl` or `helper`."""
        facts = self.facts[name]
        if name.lower() in self._exports:
            return "export"
        if facts.writes:
            return "etl"
        scalar = facts.type == "function" and not facts.result_sets
        runs = self.estate.usage_of(name).executions
        # A run of a function is mostly a run of the object that calls it.
        called_only = name in self._used and (facts.type == "function" or not runs)
        return "helper" if scalar or called_only else "export"

    def upstream(self, name: str) -> list[str]:
        """Return the objects that write what this one reads, the nearest first."""
        found: list[str] = []
        level = [name]
        while level:
            tables = {table for item in level for table in self.facts[item].reads}
            writers = {
                writer for table in tables for writer in self._writers.get(table.lower(), ())
            }
            level = sorted(writers - {name, *found})
            found += level
        return found

    def dependencies(self, names: Iterable[str]) -> list[str]:
        """Return the views, functions and procedures that these objects use, at any depth."""
        known, found = set(names), set[str]()
        level = known
        while level:
            used = {item for name in level for item in self.facts[name].depends_on}
            level = {item for item in used if item in self.facts} - found - known
            found |= level
        return sorted(found)

    @cached_property
    def advice(self) -> dict[str, Advice]:
        """Return the recommendation of every object."""
        roles = {name: self.role(name) for name in self.facts}
        found = self._of_exports([name for name, role in roles.items() if role == "export"])
        kept = [name for name, item in found.items() if item.recommendation != "retire"]
        needed_by: dict[str, str] = {}
        for name in kept:
            chain = self.upstream(name)
            for item in (*chain, *self.dependencies([name, *chain])):
                needed_by.setdefault(item, name)
        for name, role in roles.items():
            if role != "export":
                found[name] = self._of_support(name, role, needed_by.get(name))
        return found

    def _of_exports(self, names: list[str]) -> dict[str, Advice]:
        runs = {name: self.estate.usage_of(name).executions for name in names}
        found: dict[str, Advice] = {}
        for name in names:
            if runs[name] == 0 and name.lower() not in self._exports:
                kept_by = self._workbooks_say(name)
                if kept_by is not None:
                    found[name] = kept_by
                    continue
                text = f"No run in {PERIOD} days. {self._quiet()}"
                if any(job.enabled for job in self.estate.jobs_of.get(name, ())):
                    text += " An enabled job still names it."
                found[name] = Advice("retire", text)
        kept: list[str] = []
        for name in sorted(set(names) - set(found), key=lambda item: (-(runs[item] or 0), item)):
            twin = next((other for other in kept if self._is_twin(name, other)), None)
            if twin is not None:
                reason = (
                    f"Same tables and nearly the same columns as `{twin}`. Compare the filters."
                )
                found[name] = Advice(f"merge-with:{twin}", reason)
                continue
            kept.append(name)
            count = runs[name]
            if name.lower() in self._exports:
                reason = "A person declared it an export."
            elif count is None:
                reason = "Its usage is not known. Ask who needs it before you migrate it."
            else:
                reason = f"{count} run{'s' if count != 1 else ''} in {PERIOD} days."
            found[name] = Advice("migrate", reason)
        return found

    def _is_twin(self, one: str, two: str) -> bool:
        first, second = self.facts[one], self.facts[two]

        def shown(facts: ModuleFacts) -> set[str]:
            return {column.name.lower() for part in facts.result_sets for column in part.columns}

        def lineage(facts: ModuleFacts) -> set[str]:
            return {*facts.reads, *facts.columns}

        return (
            _overlap(shown(first), shown(second)) > OVERLAP
            and _overlap(lineage(first), lineage(second)) > OVERLAP
        )

    def _of_support(self, name: str, role: str, needed_by: str | None) -> Advice:
        what = "It loads tables" if role == "etl" else "It computes values"
        if needed_by is not None:
            return Advice("absorb", f"{what} that `{needed_by}` needs.")
        runs = self.estate.usage_of(name).executions
        if runs == 0:
            return Advice("retire", f"No export that stays needs it. {self._quiet()}")
        known = "It still runs" if runs else "Its usage is not known"
        uses = "reads its tables" if role == "etl" else "uses it"
        return Advice("absorb", f"{known}, but no export that stays {uses}. Find out who does.")

    def inventory(self) -> dict[str, Any]:
        """Return the content of `inventory/inventory.yaml`."""
        estate = self.estate
        source = {"kind": estate.kind, "mode": estate.mode, "connection": estate.connection}
        return {
            "source": source,
            "workbooks": "not_scanned" if self.workbooks is None else list(self.workbooks),
            "warnings": list(estate.warnings),
            "objects": [self._entry(name, facts) for name, facts in self.facts.items()],
        }

    def _entry(self, name: str, facts: ModuleFacts) -> dict[str, Any]:
        usage, advice = self.estate.usage_of(name), self.advice[name]
        return {
            "object": name,
            "type": facts.type,
            "role": self.role(name),
            "recommendation": advice.recommendation,
            "reason": advice.reason,
            "executions_180d": usage.executions,
            "last_executed_on": usage.last_on,
            "last_executed_by": usage.last_by,
            "jobs": [
                {"job": j.name, "step": j.step, "schedule": j.schedule, "enabled": j.enabled}
                for j in self.estate.jobs_of.get(name, ())
            ],
            "result_sets": len(facts.result_sets),
            "reads": list(facts.reads),
            "writes": list(facts.writes),
            "depends_on": list(facts.depends_on),
            "upstream_chain": self.upstream(name),
            "complexity": complexity_of(facts, self.workbook_items(name)),
            "parse_status": facts.parse_status,
            "needs_human_review": bool(facts.review),
            "review": list(facts.review),
            "definition_sha256": text_digest(self.estate.catalog.definition(name).text),
        }


def exports_of(overrides: Mapping[str, Any] | None) -> frozenset[str]:
    """Return the objects that people declared to be exports in the plan."""
    entries = (overrides or {}).get("overrides") or []
    return frozenset(item["object"] for item in entries if item.get("role") == "export")
