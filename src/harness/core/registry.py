"""Finds bindings through entry points, without importing their tools (SPEC 4.2)."""

from __future__ import annotations

import sys
from functools import cache
from importlib import import_module
from importlib.metadata import EntryPoints, entry_points
from importlib.util import find_spec
from typing import Any

from harness.errors import BindingNotImplementedError, BindingNotInstalledError, ConfigError
from harness.interfaces import BindingInfo

EXTRACTORS = "extractors"

LAYERS: tuple[str, ...] = (
    "access_policy",
    "alerting",
    "approvals",
    "break_store",
    "catalog",
    "connectors",
    "delivery",
    EXTRACTORS,
    "infrastructure",
    "ingestion",
    "lineage",
    "mdm",  # reserved, no binding in this phase (SPEC 33.4)
    "monitoring",
    "orchestration",
    "report",
    "secrets",
    "semantic",
    "transform",
)


@cache
def _installed(path: tuple[str, ...]) -> EntryPoints:
    """Read the packages of an import path once: it takes some hundredths of a second each time."""
    return entry_points()


def entry_point_group(layer: str) -> str:
    """Return the entry-point group that holds the bindings of a layer."""
    return "harness.extractors" if layer == EXTRACTORS else f"harness.bindings.{layer}"


def check_layer(layer: str) -> None:
    """Raise ConfigError when the layer does not exist."""
    if layer not in LAYERS:
        raise ConfigError(f"Unknown layer '{layer}'. Known layers: {', '.join(LAYERS)}.")


def discover_bindings(layer: str | None = None) -> list[BindingInfo]:
    """Return registered bindings sorted by layer and name."""
    if layer is not None:
        check_layer(layer)
    found: list[BindingInfo] = []
    for current in LAYERS if layer is None else (layer,):
        group = entry_point_group(current)
        for point in _installed(tuple(sys.path)).select(group=group):
            try:
                info = point.load()
            except (ImportError, AttributeError) as error:
                raise ConfigError(
                    f"Entry point '{point.name}' in '{group}' cannot be loaded: {error}"
                ) from error
            if not isinstance(info, BindingInfo):
                raise ConfigError(f"Entry point '{point.name}' in '{group}' is not a BindingInfo.")
            if (info.layer, info.name) != (current, point.name):
                raise ConfigError(
                    f"Entry point '{point.name}' in '{group}' declares '{info.layer}/{info.name}'."
                )
            found.append(info)
    return sorted(found, key=lambda info: (info.layer, info.name))


def _can_import(module: str) -> bool:
    """Tell whether a module exists. For a dotted name, the parent may be missing too."""
    try:
        return find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def is_installed(info: BindingInfo) -> bool:
    """Tell whether every package the binding needs can be imported."""
    return all(_can_import(module) for module in info.modules)


def require(layer: str, name: str) -> BindingInfo:
    """Return a usable binding, or explain why it cannot be used."""
    for info in discover_bindings(layer):
        if info.name == name:
            if not is_installed(info):
                raise BindingNotInstalledError(layer, name, info.extra)
            if not info.implemented:
                raise BindingNotImplementedError(layer, name, info.approach)
            return info
    raise ConfigError(f"Unknown binding '{layer}/{name}'. See: harness bindings list")


def load(layer: str, name: str) -> Any:
    """Return the class of a usable binding. Only now its module is imported."""
    info = require(layer, name)
    module, _, attribute = (info.factory or "").partition(":")
    if not attribute:
        raise ConfigError(f"Binding '{layer}/{name}' names no class.")
    return getattr(import_module(module), attribute)
