"""Finds what a transform names: its spec, its inputs, their contracts and who builds them."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.transform import TransformSpec
from harness.core.project import Project, custom_property, find
from harness.core.refdata.data import refdata_for
from harness.core.transform.calendar import HOLIDAYS
from harness.errors import ConfigError


def read_transform(project: Project, transform_id: str) -> TransformSpec:
    """Return a transform spec, or explain why it cannot be used."""
    found = project.by_id("transform").get(transform_id)
    if found is None:
        known = ", ".join(sorted(project.ids("transform"))) or "none"
        raise ConfigError(f"Unknown transform `{transform_id}`. Known: {known}.")
    try:
        return TransformSpec.model_validate(found.data)
    except ValidationError as error:
        raise ConfigError(f"{found.path} is not valid. Run: harness lint") from error


def inputs_of(data: Mapping[str, Any]) -> dict[str, str]:
    """Return what a transform reads by alias; a calendar reads its holidays."""
    found = {str(alias): str(target) for alias, target in (data.get("inputs") or {}).items()}
    if data.get("pattern") == "calendar" and data.get("holidays_ref"):
        found[HOLIDAYS] = str(data["holidays_ref"])
    return found


def builder_of(project: Project, target: str) -> str | None:
    """Return the transform or the reference table that builds an id or a contract, if any."""
    transforms = project.by_id("transform")
    if target in transforms:
        return target
    # First, so that no transform takes the place of data that a steward approved.
    if (table := refdata_for(project, target)) is not None:
        return table
    for transform_id, artifact in sorted(transforms.items()):
        if (artifact.data.get("output") or {}).get("contract") == target:
            return transform_id
    return None


def contract_of(project: Project, name: str) -> Mapping[str, Any]:
    """Return a contract that must exist."""
    found = project.by_id("contract").get(name)
    if found is None:
        raise ConfigError(f"The contract `{name}` does not exist.")
    return found.data


def column_names(contract: Mapping[str, Any]) -> list[str]:
    """Return the column names of a contract, in order."""
    tables = contract.get("schema") or [{}]
    return [str(name) for _, name in find(tables[0], "properties.*.name")]


def server_of(contract: Mapping[str, Any], platform: str) -> dict[str, Any] | None:
    """Return the server entry of a contract for a platform."""
    for _, server in find(contract, "servers.*"):
        if isinstance(server, dict) and platform in (
            server.get("type"),
            custom_property(server, "harness.platform"),
        ):
            return server
    return None
