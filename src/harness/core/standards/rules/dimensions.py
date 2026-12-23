"""Rules of SPEC 32 on dimensions: TRF-006 (conformed) and TRF-007 (late-arriving)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from harness.core.artifacts.knowledge import Rule
from harness.core.project import Artifact
from harness.core.standards.registry import Context, Hit, mapping, rule
from harness.core.standards.rules.common import documents, hit


@dataclass(frozen=True, slots=True)
class _Registered:
    """One entry of `catalog/conformed_dimensions.yaml` and the transforms behind it."""

    dimension: str
    product: str
    contract: str
    builders: frozenset[str]
    natural_keys: frozenset[frozenset[str]]
    # The builders and every transform they read.
    sources: frozenset[str]


def _output(spec: Artifact) -> tuple[str, str]:
    """The contract and the relation name of a transform."""
    output = mapping(spec.data.get("output"))
    return str(output.get("contract") or ""), str(output.get("name") or "")


def _inputs(spec: Artifact) -> set[str]:
    return {str(value) for value in mapping(spec.data.get("inputs")).values()}


def _natural_key(spec: Artifact) -> frozenset[str]:
    """The natural key of a dimension, empty for the other patterns."""
    key = spec.data.get("natural_key")
    dimension = str(spec.data.get("pattern", "")).startswith("dimension_")
    return frozenset(map(str, key)) if dimension and isinstance(key, list) else frozenset()


def _with_sources(builders: frozenset[str], specs: Mapping[str, Artifact]) -> frozenset[str]:
    """The ids of the builders and of every transform upstream of them."""
    by_contract: dict[str, list[str]] = {}
    for name, spec in specs.items():
        by_contract.setdefault(_output(spec)[0], []).append(name)
    found: set[str] = set()
    waiting = sorted(builders)
    while waiting:
        name = waiting.pop()
        if name in found or name not in specs:
            continue
        found.add(name)
        for value in _inputs(specs[name]):
            waiting += [value] if value in specs else by_contract.get(value, [])
    return frozenset(found)


def _registry(context: Context, specs: Mapping[str, Artifact]) -> list[_Registered]:
    found = []
    for registry in documents(context, "conformed_dimensions"):
        entries = registry.data.get("dimensions")
        for entry in entries if isinstance(entries, list) else []:
            contract = str(mapping(entry).get("contract") or "")
            dimension = str(mapping(entry).get("dimension") or "")
            if not contract or not dimension:
                continue  # the schema reports it
            builders = frozenset(name for name in specs if _output(specs[name])[0] == contract)
            found.append(
                _Registered(
                    dimension=dimension,
                    product=str(mapping(entry).get("product") or ""),
                    contract=contract,
                    builders=builders,
                    natural_keys=frozenset(_natural_key(specs[name]) for name in builders),
                    sources=_with_sources(builders, specs),
                )
            )
    return found


def _bare(name: str) -> str:
    """A dimension or relation name without the prefixes `mart_`, `int_`, `stg_` and `dim_`."""
    for prefix in ("mart_", "int_", "stg_", "dim_"):
        name = name.removeprefix(prefix)
    return name


def _same_dimension(spec: Artifact, entry: _Registered) -> str:
    """Say why a transform builds a registered dimension again, or nothing (Q-096)."""
    contract, relation = _output(spec)
    names = {_bare(relation), _bare(contract.rsplit(".", 1)[-1])}
    if _bare(entry.dimension) in names:
        return "has its name"
    key = _natural_key(spec)
    if key and key in entry.natural_keys:
        return f"has its natural key ({', '.join(sorted(key))})"
    return ""


@rule("TRF-006")
def conformed_dimensions(context: Context, item: Rule) -> Iterator[Hit]:
    """Marts and dimensions do not build a registered conformed dimension again."""
    specs = {str(spec.data.get("id")): spec for spec in documents(context, "transform")}
    registry = _registry(context, specs)
    for name, spec in specs.items():
        dimension = str(spec.data.get("pattern", "")).startswith("dimension_")
        if spec.data.get("layer") != "mart" and not dimension:
            continue  # staging cleans one source table and may share the name of a dimension
        for entry in registry:
            if name in entry.sources or _inputs(spec) & {entry.contract, *entry.builders}:
                continue
            reason = _same_dimension(spec, entry)
            if reason:
                detail = (
                    f"Transform '{name}' {reason}: dimension `{entry.dimension}` is registered as "
                    f"{entry.contract} of product {entry.product}."
                )
                yield hit(spec, ("output",), detail=detail)


@rule("TRF-007")
def late_dimensions(context: Context, item: Rule) -> Iterator[Hit]:
    """Incremental facts read late rows again and have a key for a member that is missing."""
    for spec in documents(context, "transform"):
        fact = str(spec.data.get("pattern", "")).startswith("fact_")
        if not fact or spec.data.get("materialization") != "incremental":
            continue
        settings = mapping(spec.data.get("incremental"))
        missing = []
        if not mapping(settings.get("cursor")).get("lookback"):
            missing.append("`incremental.cursor.lookback`")
        if spec.data.get("unknown_member") in (None, ""):
            missing.append("`unknown_member`")
        if missing:
            path = ("incremental",) if "incremental" in spec.data else ("materialization",)
            detail = f"Incremental fact '{spec.data.get('id')}' has no {' and no '.join(missing)}."
            yield hit(spec, path, detail=detail)
