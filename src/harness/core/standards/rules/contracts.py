"""Contract rules CON-002 to CON-008 and CON-010 (SPEC 14)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.project import custom_property
from harness.core.standards.registry import Context, Hit, items, rule, text
from harness.core.standards.rules.common import (
    column_target,
    contract_id,
    contracts,
    documents,
    hit,
    objects,
    primary_key,
    properties,
)

GROUP_BY = re.compile(r"group by (.+?) having ")
HAVING = re.compile(r"having count\(\*\) > 1")


@rule("CON-002")
def purpose(context: Context, item: Rule) -> Iterator[Hit]:
    """`description.purpose` is written."""
    for contract, _ in contracts(context, item):
        description = contract.data.get("description")
        found = description.get("purpose") if isinstance(description, dict) else None
        if not text(found):
            path = ("description", "purpose") if isinstance(description, dict) else ()
            yield hit(contract, path, contract=contract_id(contract))


@rule("CON-003")
def one_owner(context: Context, item: Rule) -> Iterator[Hit]:
    """Exactly one team member has the owner role (roles compare without case).

    `team.members` is the ODCS form; the deprecated array form `team: [...]` lists the members
    directly and counts the same way.
    """
    role = str(item.params.get("role", "owner"))
    for contract, _ in contracts(context, item):
        team = contract.data.get("team")
        if isinstance(team, list):
            members: object = team
            path: tuple[str, ...] = ("team",)
        else:
            members = team.get("members") if isinstance(team, dict) else None
            path = ("team", "members") if isinstance(members, list) else ()
        owners = [
            member
            for member in (members if isinstance(members, list) else [])
            if isinstance(member, dict)
            and str(member.get("role", "")).strip().casefold() == role.casefold()
        ]
        if len(owners) != 1:
            yield hit(contract, path, contract=contract_id(contract), count=len(owners), role=role)


@rule("CON-004")
def descriptions(context: Context, item: Rule) -> Iterator[Hit]:
    """Every property has a description; the contract's own is CON-002."""
    for contract, _ in contracts(context, item):
        for path, prop, _ in properties(contract):
            if not text(prop.get("description")):
                target = column_target(contract, prop)
                yield hit(
                    contract, path, target, contract=contract_id(contract), name=prop.get("name")
                )


@rule("CON-005")
def classification(context: Context, item: Rule) -> Iterator[Hit]:
    """Every property has a classification that the classification policy knows."""
    levels = _levels(context)
    for contract, _ in contracts(context, item):
        for path, prop, _ in properties(contract):
            value = prop.get("classification")
            if not text(value):
                problem = "has no classification"
            elif levels and value not in levels:
                problem = f"has classification '{value}', which is not a level of the policy"
            else:
                continue
            yield hit(
                contract,
                (*path, "classification") if value is not None else path,
                column_target(contract, prop),
                contract=contract_id(contract),
                name=prop.get("name"),
                problem=problem,
            )


def _levels(context: Context) -> set[str]:
    found: set[str] = set()
    for policy in documents(context, "classification_policy"):
        for level in policy.data.get("levels") or []:
            if isinstance(level, dict) and isinstance(level.get("name"), str):
                found.add(level["name"])
    return found


@rule("CON-006")
def semantic_types(context: Context, item: Rule) -> Iterator[Hit]:
    """Mart properties have a semantic type; measures have synonyms in every locale."""
    locales = [str(locale) for locale in items(item, "locales")] or ["en", "vi"]
    for contract, _ in contracts(context, item):
        for path, prop, _ in properties(contract):
            kind = prop.get("semanticType")
            values: dict[str, object] = {
                "contract": contract_id(contract),
                "name": prop.get("name"),
            }
            target = column_target(contract, prop)
            if not text(kind):
                yield hit(contract, path, target, **values, problem="has no semanticType")
                continue
            if kind != "measure":
                continue
            synonyms = prop.get("synonyms")
            have = {
                entry.get("locale")
                for entry in (synonyms if isinstance(synonyms, list) else [])
                if isinstance(entry, dict) and text(entry.get("synonym"))
            }
            missing = [locale for locale in locales if locale not in have]
            if missing:
                where = (*path, "synonyms") if isinstance(synonyms, list) else path
                problem = f"is a measure without synonyms in {', '.join(missing)}"
                yield hit(contract, where, target, **values, problem=problem)


@rule("CON-007")
def row_count_and_key(context: Context, item: Rule) -> Iterator[Hit]:
    """Each object has a rowCount rule and a duplicateValues rule on its primary key."""
    for contract, _ in contracts(context, item):
        for path, obj in objects(contract):
            values = {"contract": contract_id(contract), "name": obj.get("name")}
            rules = _quality(obj)
            if not any(entry.get("metric") == "rowCount" for entry in rules):
                yield hit(contract, path, **values, check="rowCount")
            key = primary_key(obj)
            if key and not _key_checked(obj, key):
                yield hit(contract, path, **values, check=f"duplicateValues on ({', '.join(key)})")


def _quality(owner: dict[str, Any]) -> list[dict[str, Any]]:
    rules = owner.get("quality")
    return [
        entry for entry in (rules if isinstance(rules, list) else []) if isinstance(entry, dict)
    ]


def _key_checked(obj: dict[str, Any], key: list[str]) -> bool:
    """`duplicateValues` on the key, or a SQL rule counting duplicate keys (SPEC 5.1 example).

    Every form must allow no duplicate at all: a threshold above zero does not prove a key.
    """
    if any(_counts_duplicates(entry, key) for entry in _quality(obj)):
        return True
    for entry in _quality(obj):
        arguments = entry.get("arguments")
        columns = arguments.get("properties") if isinstance(arguments, dict) else None
        if (
            _duplicates_must_be_zero(entry)
            and isinstance(columns, list)
            and sorted(map(str, columns)) == sorted(key)
        ):
            return True
    if len(key) == 1:
        for prop in obj.get("properties") or []:
            if isinstance(prop, dict) and prop.get("name") == key[0]:
                return any(_duplicates_must_be_zero(entry) for entry in _quality(prop))
    return False


def _duplicates_must_be_zero(entry: dict[str, Any]) -> bool:
    return entry.get("metric") == "duplicateValues" and _zero(entry)


def _zero(entry: dict[str, Any]) -> bool:
    """`mustBe: 0`, `mustBeLessOrEqualTo: 0` or `mustBeLessThan: 1` (ODCS operators)."""

    def number(name: str) -> object:
        value = entry.get(name)
        return None if isinstance(value, bool) else value

    return (
        number("mustBe") == 0
        or number("mustBeLessOrEqualTo") == 0
        or (number("mustBeLessThan") == 1)
    )


def _counts_duplicates(entry: dict[str, Any], key: list[str]) -> bool:
    """A `sql` rule that groups by exactly the key columns, keeps groups above one row, and is 0."""
    query = " ".join(str(entry.get("query", "")).lower().split())
    if entry.get("type") != "sql" or not _zero(entry):
        return False
    grouped = GROUP_BY.search(query)
    columns = {part.strip() for part in grouped.group(1).split(",")} if grouped else set()
    return columns == set(key) and HAVING.search(query) is not None


@rule("CON-008")
def latency(context: Context, item: Rule) -> Iterator[Hit]:
    """The contract declares a latency SLA."""
    wanted = str(item.params.get("property", "latency"))
    for contract, _ in contracts(context, item):
        sla = contract.data.get("slaProperties")
        entries = sla if isinstance(sla, list) else []
        if not any(
            isinstance(entry, dict) and entry.get("property") == wanted for entry in entries
        ):
            path = ("slaProperties",) if isinstance(sla, list) else ()
            yield hit(contract, path, contract=contract_id(contract), property=wanted)


@rule("CON-010")
def migrated_from(context: Context, item: Rule) -> Iterator[Hit]:
    """Mart contracts name the legacy output they replace."""
    for contract, _ in contracts(context, item):
        if not text(custom_property(contract.data, "harness.migratedFrom")):
            path = ("customProperties",) if "customProperties" in contract.data else ()
            yield hit(contract, path, contract=contract_id(contract))
