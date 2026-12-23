"""Modeling and parity rules: MOD-004, MOD-005 and PAR-001 to PAR-004."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.packs.lock import LOCK, compute, up_to_date
from harness.core.project import Artifact, custom_property
from harness.core.sql.check import CLOCKS
from harness.core.sql.files import transform_of
from harness.core.sql.parse import calls, parse
from harness.core.standards.registry import Context, Hit, items, number, rule, text
from harness.core.standards.rules.common import documents, hit
from harness.errors import ConfigError, HarnessError


@rule("MOD-004")
def deterministic(context: Context, item: Rule) -> Iterator[Hit]:
    """Mart SQL calls no clock or random function."""
    banned = {str(name).lower() for name in items(item, "functions")}
    for sql in context.project.of("canonical_sql"):
        if not _is_mart(context, sql):
            continue
        try:
            parsed = parse(sql.text)
        except HarnessError:
            continue  # NEU-002 reports SQL that does not parse
        for call in calls(parsed.tokens):
            if call.name.lower() in banned:
                yield Hit(f"{sql.path}:{call.line}", {"function": call.name})
        for token in parsed.tokens:
            if token.token_type in CLOCKS:
                yield Hit(f"{sql.path}:{token.line}", {"function": token.text.lower()})


def _is_mart(context: Context, sql: Artifact) -> bool:
    try:
        return transform_of(context.project, sql.path).data.get("layer") == "mart"
    except ConfigError:
        return False  # NEU-002 reports SQL that no transform names


@rule("MOD-005")
def generated(context: Context, item: Rule) -> Iterator[Hit]:
    """Generated files that the harness can rebuild offline equal their rebuild.

    CODEOWNERS is GOV-004; `build/` is never committed (guard).
    """
    if not (context.root / LOCK).is_file():
        return
    command = "harness packs lock"
    try:
        lock = compute(context.root, context.env)
    except HarnessError as error:
        yield Hit(LOCK, {"file": LOCK, "command": command}, hint=str(error))
        return
    if not up_to_date(context.root, lock):
        yield Hit(LOCK, {"file": LOCK, "command": command})


def _parity(manifest: Artifact) -> dict[str, Any]:
    parity = manifest.data.get("parity")
    return parity if isinstance(parity, dict) else {}


def _measures(manifest: Artifact) -> Iterator[tuple[str, dict[str, Any]]]:
    measures = _parity(manifest).get("measures")
    for name, measure in measures.items() if isinstance(measures, dict) else []:
        if isinstance(measure, dict):
            yield str(name), measure


def _loose(measure: dict[str, Any]) -> bool:
    return any(
        isinstance(measure.get(key), int | float) and measure[key] > 0
        for key in ("abs_tolerance", "rel_tolerance")
    )


@rule("PAR-001")
def tolerance_reason(context: Context, item: Rule) -> Iterator[Hit]:
    """A tolerance above zero has a reason."""
    for manifest in documents(context, "manifest"):
        for name, measure in _measures(manifest):
            if _loose(measure) and not text(measure.get("reason")):
                yield hit(manifest, ("parity", "measures", name), measure=name)


@rule("PAR-002")
def regulatory_zero(context: Context, item: Rule) -> Iterator[Hit]:
    """Regulatory migrations compare with zero tolerance."""
    contracts = context.project.by_id("contract")
    for manifest in documents(context, "manifest"):
        target = manifest.data.get("target")
        contract = contracts.get(str(target.get("contract"))) if isinstance(target, dict) else None
        flagged = contract is not None and custom_property(contract.data, "harness.regulatory")
        if manifest.data.get("regulatory") is not True and flagged is not True:
            continue
        for name, measure in _measures(manifest):
            if _loose(measure):
                migration = manifest.data.get("id")
                yield hit(manifest, ("parity", "measures", name), migration=migration, measure=name)


@rule("PAR-004")
def accepted_cap(context: Context, item: Rule) -> Iterator[Hit]:
    """No case has more accepted differences than `max_per_case` (Q-086)."""
    cap = number(item, "max_per_case", 10)
    for manifest in documents(context, "manifest"):
        accepted = manifest.data.get("accepted_differences")
        counts: dict[str, int] = {}
        for entry in accepted if isinstance(accepted, list) else []:
            if isinstance(entry, dict):
                case = str(entry.get("case"))
                counts[case] = counts.get(case, 0) + 1
        for case, count in sorted(counts.items()):
            if count > cap:
                detail = (
                    f"Case `{case}` of {manifest.data.get('id')} has {count} accepted differences, "
                    f"more than {cap}."
                )
                yield hit(manifest, ("accepted_differences",), detail=detail)


@rule("PAR-003")
def boundary_case(context: Context, item: Rule) -> Iterator[Hit]:
    """At least `min_cases` parity cases, one of them on a boundary."""
    minimum = number(item, "min_cases", 2)
    markers = [str(marker) for marker in items(item, "boundary_markers")]
    for manifest in documents(context, "manifest"):
        parity = _parity(manifest)
        if not parity:
            continue
        cases = parity.get("cases")
        names = [
            str(case.get("name"))
            for case in (cases if isinstance(cases, list) else [])
            if isinstance(case, dict)
        ]
        boundary = any(marker in name for name in names for marker in markers)
        if len(names) < minimum or not boundary:
            path = ("parity", "cases") if "cases" in parity else ("parity",)
            yield hit(manifest, path, migration=manifest.data.get("id"), min_cases=minimum)
