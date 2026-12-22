"""Resolve the packs that `harness.yaml` pins, with the packs they depend on (SPEC 15.1).

Packs live in this repository (D-037), so each has one version: resolving checks that this version
meets every constraint that asks for it, and that the harness meets `requires.harness`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from harness import __version__
from harness.core.artifacts.config import PackPin
from harness.core.packs.versions import satisfies
from harness.core.project import Artifact, Project
from harness.errors import ConfigError


@dataclass(frozen=True)
class ResolvedPack:
    """A pack the project uses."""

    name: str
    version: str
    status: str
    folder: str
    pinned: str | None  # the constraint of `harness.yaml`; None when only a dependency
    required_by: tuple[str, ...] = ()


@dataclass
class _Walk:
    project: Project
    asked: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # name -> (who, range)
    order: list[str] = field(default_factory=list)


def pack_file(project: Project, name: str) -> Artifact:
    """Return `packs/<name>/pack.yaml`, readable and valid enough to resolve."""
    found = project.artifacts.get(f"packs/{name}/pack.yaml")
    if found is None:
        raise ConfigError(f"Pack `{name}` has no packs/{name}/pack.yaml.")
    if found.error is not None or not isinstance(found.data, dict):
        raise ConfigError(f"packs/{name}/pack.yaml cannot be read: {found.error}")
    return found


def resolve(project: Project, pins: Sequence[PackPin]) -> list[ResolvedPack]:
    """Return every pack the pins need, sorted by name, or say why they cannot be met."""
    walk = _Walk(project)
    for pin in pins:
        walk.asked.setdefault(pin.name, []).append(("harness.yaml", pin.version))
        _visit(walk, pin.name, ())
    pinned = {pin.name: pin.version for pin in pins}
    found = []
    for name in sorted(walk.asked):
        data: dict[str, Any] = pack_file(project, name).data
        version = str(data.get("version"))
        for who, wanted in walk.asked[name]:
            _check(name, version, wanted, who)
        harness = (data.get("requires") or {}).get("harness")
        if isinstance(harness, str):
            _check(name, __version__, harness, f"`requires.harness` of {name}", what="harness")
        found.append(
            ResolvedPack(
                name=name,
                version=version,
                status=str(data.get("status")),
                folder=f"packs/{name}",
                pinned=pinned.get(name),
                required_by=tuple(sorted({who for who, _ in walk.asked[name]} - {"harness.yaml"})),
            )
        )
    return found


def _visit(walk: _Walk, name: str, path: tuple[str, ...]) -> None:
    """Walk `depends_on`, refusing a cycle."""
    if name in path:
        cycle = " -> ".join([*path[path.index(name) :], name])
        raise ConfigError(f"Packs depend on each other in a cycle: {cycle}.")
    if name in walk.order:
        return
    data = pack_file(walk.project, name).data
    for item in data.get("depends_on") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            walk.asked.setdefault(item["name"], []).append((name, str(item.get("version"))))
            _visit(walk, item["name"], (*path, name))
    walk.order.append(name)


def _check(name: str, version: str, wanted: str, who: str, *, what: str | None = None) -> None:
    """Refuse a version that does not meet a constraint, naming who asks for it."""
    try:
        ok = satisfies(version, wanted)
    except ValueError as error:
        raise ConfigError(f"{who} asks for {what or name} `{wanted}`: {error}") from error
    if not ok:
        raise ConfigError(
            f"{who} asks for {what or f'pack {name}'} `{wanted}`, but it is {version}."
        )
