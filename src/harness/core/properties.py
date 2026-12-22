"""Registry of `harness.*` custom properties (SPEC Appendix A). Others are errors (D-044)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter

from harness.core.artifacts.base import (
    AccessPolicyId,
    Identifier,
    IngestId,
    MetricRef,
    Model,
    ProductId,
    Slug,
    Text,
    TimeZone,
    TransformId,
)
from harness.core.artifacts.transform import PhysicalDesign
from harness.core.loading import DataPath

PREFIX = "harness."

type Place = Literal["contract", "column", "server", "product", "output port", "other"]


class RowAccessPolicy(Model):
    """Value of `harness.rowAccessPolicy`."""

    description: Text
    predicate: Text


class CostBudget(Model):
    """Value of `harness.costBudget`."""

    max_seconds: Annotated[int | float, Field(gt=0)] | None = None
    max_bytes_scanned: Annotated[int, Field(gt=0)] | None = None


class PersonalData(Model):
    """Value of `harness.personalData`."""

    category: Identifier
    subject_key: bool
    purpose: Annotated[list[Identifier], Field(min_length=1)]
    lawful_basis_ref: Text | None = None


type Kind = Literal["sys", "land", "in", "legacy", "mart", "ref"]
type AccessMode = Literal["sql", "semantic", "delivery", "share", "api", "reverse_etl"]
type LegacyVersion = Annotated[
    str, Field(pattern=r"^legacy\.[a-z0-9_-]+\.[a-z0-9_-]+@\d+\.\d+\.\d+$")
]
type LegacyObjectRef = Annotated[str, Field(pattern=r"^[^.#]+\.[^.#]+\.[^#]+#.+$")]
type EntityRef = Annotated[str, Field(pattern=r"^[a-z0-9-]+/[a-z0-9_]+@\d+$")]


class Constant(Model):
    """A constant in `harness.columnMap`: a plain string there is always a column (D-054)."""

    const: Text | int | float | bool


@dataclass(frozen=True, slots=True)
class PropertySpec:
    """Where a property may stand and what its value looks like."""

    place: Place
    value: TypeAdapter[Any]
    contract_kinds: tuple[str, ...] = ()  # empty means every kind


def _spec(place: Place, value: Any, *contract_kinds: str) -> PropertySpec:
    return PropertySpec(place, TypeAdapter(value), contract_kinds)


PROPERTIES: dict[str, PropertySpec] = {
    "harness.accessModes": _spec("output port", Annotated[list[AccessMode], Field(min_length=1)]),
    "harness.businessTimezone": _spec("contract", TimeZone, "mart"),  # D-047
    "harness.accessPolicy": _spec("contract", AccessPolicyId, "mart"),
    "harness.columnMap": _spec("contract", dict[Identifier, Identifier | Constant], "in"),  # D-054
    "harness.controlTotal": _spec("column", bool, "land", "in", "mart"),
    "harness.costBudget": _spec("contract", CostBudget, "mart"),
    "harness.implementsReference": _spec("contract", EntityRef, "in"),
    "harness.ingestionSpec": _spec("contract", IngestId, "land"),
    "harness.kind": _spec("contract", Kind),
    "harness.legacyObject": _spec("contract", LegacyObjectRef, "legacy"),
    "harness.legacyWorkbooks": _spec("contract", list[Text], "legacy"),
    "harness.metricRef": _spec("column", MetricRef, "mart"),
    "harness.migratedFrom": _spec("contract", LegacyVersion, "mart"),
    "harness.personalData": _spec("column", PersonalData),
    "harness.physical": _spec("contract", PhysicalDesign, "land"),  # D-051
    "harness.platform": _spec("server", Identifier),
    "harness.regulatory": _spec("contract", bool, "mart"),
    "harness.replacedBy": _spec("product", ProductId),
    "harness.replaces": _spec("product", ProductId),
    "harness.retentionClass": _spec("contract", Slug),
    "harness.rowAccessPolicy": _spec("contract", RowAccessPolicy, "mart"),
    "harness.transform": _spec("contract", TransformId, "in", "mart"),
}


@dataclass(frozen=True, slots=True)
class FoundProperty:
    """One custom property, where it stands and the path of its entry."""

    key: str
    value: Any
    place: Place
    path: DataPath


def _place(path: DataPath, root: Place) -> Place:
    """Tell what the owner of a `customProperties` list is."""
    if not path:
        return root
    if path[-1] == "items":
        return "column"
    if not isinstance(path[-1], int):
        return "other"
    if path[-2] == "properties":
        return "column"
    if path[:-1] == ("servers",):
        return "server"
    if path[:-1] == ("outputPorts",):
        return "output port"
    return "other"


def harness_properties(data: Any, root: Place, path: DataPath = ()) -> Iterator[FoundProperty]:
    """Yield every `harness.*` property of a contract or product, at any depth."""
    if isinstance(data, dict):
        entries = data.get("customProperties")
        for index, entry in enumerate(entries if isinstance(entries, list) else []):
            key = entry.get("property") if isinstance(entry, dict) else None
            if isinstance(key, str) and key.startswith(PREFIX):
                where = (*path, "customProperties", index)
                yield FoundProperty(key, entry.get("value"), _place(path, root), where)
        for name, item in data.items():
            if name != "customProperties":
                yield from harness_properties(item, root, (*path, name))
    elif isinstance(data, list):
        for index, item in enumerate(data):
            yield from harness_properties(item, root, (*path, index))
