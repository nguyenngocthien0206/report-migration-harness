"""Knowledge: glossary, metrics, reference contracts, rules, platforms and bindings."""

from __future__ import annotations

import unicodedata
from typing import Any

from harness.core.agent.calls import Call, tool
from harness.core.agent.tools.context import find_one
from harness.core.project import Artifact
from harness.core.registry import discover_bindings, is_installed
from harness.core.semantic.metrics import resolve
from harness.core.standards import effective_rules
from harness.errors import ConfigError

# Where a word is found in a term, best first.
FIELDS = (("id", "term_en", "term_vi"), ("synonyms_en", "synonyms_vi"), ("definition_en",))
FOUND = 10


@tool()
def search_glossary(
    call: Call, query: str, pack: str | None = None, limit: int = FOUND
) -> dict[str, Any]:
    """Search the business terms of the packs, in English or Vietnamese, with or without accents.

    Do this before you name a column. The best matches come first.
    """
    words = _fold(query).split()
    if not words or limit <= 0:
        raise ConfigError("Give a word to search for, and a `limit` above 0.")
    glossaries = call.project.of("glossary")
    packs = sorted({_pack(item) for item in glossaries})
    if pack is not None and pack not in packs:
        raise ConfigError(f"There is no glossary of pack `{pack}`. Known: {', '.join(packs)}.")
    ranked = []
    for item in glossaries:
        if pack is not None and _pack(item) != pack:
            continue
        for term in item.data.get("terms") or []:
            if (rank := _rank(term, words)) is not None:
                ranked.append((rank, str(term.get("id")), {"pack": _pack(item), **term}))
    ranked.sort(key=lambda entry: entry[:2])
    return {"terms": [term for _, _, term in ranked[:limit]], "found": len(ranked)}


def _pack(item: Artifact) -> str:
    return item.path.split("/")[1]


def _fold(text: str) -> str:
    """Return a text in lower case without accents. `đ` has no decomposition of its own."""
    plain = unicodedata.normalize("NFD", text.lower().replace("đ", "d").replace("_", " "))
    return "".join(char for char in plain if not unicodedata.combining(char))


def _rank(term: dict[str, Any], words: list[str]) -> int | None:
    for rank, names in enumerate(FIELDS):
        texts: list[Any] = []
        for name in names:
            value = term.get(name)
            texts += value if isinstance(value, list) else [value or ""]
        if any(all(word in _fold(str(text)) for word in words) for text in texts):
            return rank
    return None


@tool()
def get_metric(call: Call, metric: str) -> dict[str, Any]:
    """Return a metric of a pack, such as `retail-ecommerce/net_revenue@1`, with its parts.

    Refer to it with `harness.metricRef` instead of writing its formula again.
    """
    found = resolve(call.project, metric)
    return {
        "ref": found.ref,
        "path": found.path,
        "metric": found.metric.model_dump(mode="json", exclude_none=True, by_alias=True),
        "parts": {name: part.ref for name, part in sorted(found.parts.items())},
        "fixtures": [item.path for item in found.fixtures],
    }


@tool()
def get_reference_contract(call: Call, contract: str) -> dict[str, Any]:
    """Return a contract that a pack recommends for a common entity.

    `contract` is an id such as `ref.retail-ecommerce.orders`, or the name `orders` when only one
    pack has it.
    """
    named = [
        name for name in call.project.ids("reference_contract") if name.endswith(f".{contract}")
    ]
    found = find_one(call, "reference_contract", named[0] if len(named) == 1 else contract)
    return {"id": found.data["id"], "path": found.path, "contract": found.data}


@tool()
def get_standards(call: Call, kind: str | None = None, rule: str | None = None) -> dict[str, Any]:
    """Return the rules that apply, for one kind of file or one rule id.

    Kinds are such as `contract`, `odcs:mart`, `transform`, `ingest` and `report`. Read them
    before you name a column or write a contract.
    """
    rules = effective_rules(call.project)
    if rule is not None and rule not in rules:
        raise ConfigError(f"There is no rule `{rule}`. Known: {', '.join(sorted(rules))}.")
    kinds = sorted({name for item in rules.values() for name in item.rule.applies_to})
    # `odcs:mart` is one kind of contract; `contract` asks for the rules of all of them.
    wanted = {name for name in kinds if name == kind or (kind == "contract" and "odcs" in name)}
    if kind is not None and not wanted:
        raise ConfigError(f"No rule applies to `{kind}`. Kinds: {', '.join(kinds)}.")
    return {
        "rules": [
            {
                **item.rule.model_dump(mode="json", exclude_none=True),
                "layer": item.layer,
                "checked_by": item.checked_by,
            }
            for name, item in sorted(rules.items())
            if (rule is None or name == rule) and (kind is None or wanted & {*item.rule.applies_to})
        ]
    }


@tool()
def get_platform_profile(call: Call, platform: str) -> dict[str, Any]:
    """Return what a target platform can do: SQL dialect, types, limits and physical design."""
    path = f"platforms/{platform}/profile.yaml"
    found = call.project.artifacts.get(path)
    if found is None:
        known = ", ".join(sorted(call.project.folders("platform_profile")))
        raise ConfigError(f"There is no platform `{platform}`. Known: {known}.")
    return {"platform": platform, "path": path, "profile": found.data}


@tool()
def list_bindings(call: Call, layer: str | None = None) -> dict[str, Any]:
    """List the tools that can render a layer, and whether they are written and installed.

    The harness chooses one of them. You write the neutral spec and never the artifact of a tool.
    """
    return {
        "bindings": [
            {
                "layer": info.layer,
                "name": info.name,
                "target_status": info.target_status,
                "implemented": info.implemented,
                "installed": is_installed(info) if info.modules else None,
                "source_types": list(info.source_types),
            }
            for info in discover_bindings(layer)
        ]
    }
