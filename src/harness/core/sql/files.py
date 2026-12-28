"""Canonical SQL files of a project: the context a file is checked in, and its rendering."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.platform import (
    CanonicalFunction,
    FunctionCatalog,
    FunctionOverrides,
    PlatformProfile,
    Typemap,
)
from harness.core.project import Artifact, Project, custom_property
from harness.core.sql.check import SqlContext, check_sql
from harness.core.sql.render import render_sql
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Finding

CATALOG = "platforms/_canonical/functions.yaml"
TIMEZONE = "harness.businessTimezone"
# Server fields that qualify a relation, outermost first, per ODCS server type (D-045).
QUALIFIERS = {
    "bigquery": ("project", "dataset"),
    "clickhouse": ("database",),
    "databricks": ("catalog", "schema"),
    "duckdb": ("schema",),
    "fabric": ("database", "schema"),
    "snowflake": ("database", "schema"),
}


def transform_of(project: Project, path: str) -> Artifact:
    """Return the transform spec whose `sql` names the file."""
    path = os.path.normpath(path)
    folder, _, name = path.rpartition("/")
    for transform in project.of("transform"):
        if transform.folder == folder and transform.data.get("sql") == name:
            return transform
    raise ConfigError(f"No transform spec in {folder or '.'} names `{name}` in its `sql`.")


def catalog_of(project: Project) -> dict[str, CanonicalFunction]:
    """Return the canonical function catalog of the project by name."""
    artifact = project.artifacts.get(CATALOG)
    if artifact is None:
        raise ConfigError(f"`{CATALOG}` is missing; canonical SQL cannot be checked without it.")
    try:
        catalog = FunctionCatalog.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"`{CATALOG}` is not valid; run `harness lint`.\n{error}") from error
    return {function.name: function for function in catalog.functions}


def context_of(project: Project, path: str) -> SqlContext:
    """Build what the SQL file may use from its transform spec and the project."""
    transform = transform_of(project, path).data
    output = transform.get("output") or {}
    contract = _contract(project, output.get("contract"))
    zone = custom_property(contract, TIMEZONE)
    return SqlContext(
        path=os.path.normpath(path),
        layer=str(transform.get("layer", "")),
        aliases=frozenset(transform.get("inputs") or {}),
        parameters=frozenset(transform.get("parameters") or {}),
        functions=catalog_of(project),
        enabled=tuple(_enabled(project)),
        business_timezone=zone if isinstance(zone, str) else None,
        unknown_member=transform.get("unknown_member") is not None,
        columns=_columns(project, transform.get("inputs") or {}),
    )


def _columns(project: Project, inputs: dict[str, Any]) -> dict[str, str]:
    """Return the logical type of every input column by name, from the input contracts.

    A name that two inputs give different types is left out, so no check guesses its type.
    """
    found: dict[str, str] = {}
    clashing: set[str] = set()
    for target in inputs.values():
        transform = project.by_id("transform").get(str(target))
        name = (transform.data.get("output") or {}).get("contract") if transform else target
        for item in _contract(project, name).get("schema") or []:
            for column in item.get("properties") or [] if isinstance(item, dict) else []:
                if isinstance(column, dict) and isinstance(column.get("logicalType"), str):
                    name, kind = str(column.get("name")), column["logicalType"]
                    if found.setdefault(name, kind) != kind:
                        clashing.add(name)
    return {name: kind for name, kind in found.items() if name not in clashing}


def check_file(project: Project, path: str) -> list[Finding]:
    """Return the NEU-002 findings of one canonical SQL file of the project."""
    text = _text(project, path)
    return check_sql(text, context_of(project, path))


def render_file(project: Project, path: str, platform: str) -> str:
    """Render one canonical SQL file for a platform of `platforms/`."""
    profile = _profile(project, platform)
    findings = check_file(project, path)
    if findings:
        raise CheckFailedError(
            f"{path} fails NEU-002 ({len(findings)} findings); run `harness sql check` first."
        )
    transform = transform_of(project, path).data
    relations = {
        alias: relation
        for alias, target in (transform.get("inputs") or {}).items()
        if (relation := _relation(project, target, platform)) is not None
    }
    return render_sql(
        _text(project, path),
        profile.sql_dialect,
        relations=relations,
        business_timezone=context_of(project, path).business_timezone,
        overrides=_overrides(project, platform),
        typemap=_typemap(project, platform),
    )


def render_with(
    project: Project,
    path: str,
    platform: str,
    relations: Mapping[str, str],
    business_timezone: str | None,
    parameters: Mapping[str, tuple[str, Any]],
) -> str:
    """Render a file that passed its check, with relations and parameters settled by the caller."""
    return render_sql(
        _text(project, path),
        _profile(project, platform).sql_dialect,
        relations=relations,
        business_timezone=business_timezone,
        overrides=_overrides(project, platform),
        typemap=_typemap(project, platform),
        parameters=parameters,
    )


def render_text(
    project: Project,
    text: str,
    platform: str,
    relations: Mapping[str, str],
    business_timezone: str | None,
    parameters: Mapping[str, tuple[str, Any]],
) -> str:
    """Render canonical SQL that is not a transform's file, such as a pack check."""
    return render_sql(
        text,
        _profile(project, platform).sql_dialect,
        relations=relations,
        business_timezone=business_timezone,
        overrides=_overrides(project, platform),
        typemap=_typemap(project, platform),
        parameters=parameters,
    )


def dialect_of(project: Project, platform: str) -> str:
    """Return the SQL dialect of a platform."""
    return _profile(project, platform).sql_dialect


def _text(project: Project, path: str) -> str:
    artifact = project.artifacts.get(os.path.normpath(path))
    if artifact is None or artifact.kind != "canonical_sql":
        raise ConfigError(f"{path} is not a canonical SQL file of a transform (SPEC 4.1).")
    return artifact.text


def _contract(project: Project, name: Any) -> dict[str, Any]:
    if not isinstance(name, str):
        return {}
    artifact = project.by_id("contract").get(name)
    return artifact.data if artifact is not None else {}


def _enabled(project: Project) -> list[str]:
    config = project.artifacts.get("harness.yaml")
    platforms = config.data.get("platforms") if config is not None else None
    enabled = platforms.get("enabled") if isinstance(platforms, dict) else None
    return [str(name) for name in enabled] if isinstance(enabled, list) else []


def _profile(project: Project, platform: str) -> PlatformProfile:
    artifact = project.artifacts.get(f"platforms/{platform}/profile.yaml")
    if artifact is None:
        known = ", ".join(sorted(project.folders("platform_profile"))) or "none"
        raise ConfigError(f"Unknown platform `{platform}`. Known platforms: {known}.")
    try:
        return PlatformProfile.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{artifact.path} is not valid; run `harness lint`.\n{error}") from error


def _typemap(project: Project, platform: str) -> Typemap:
    artifact = _platform_file(project, platform, "typemap.yaml")
    try:
        return Typemap.model_validate(artifact.data)
    except ValidationError as error:
        raise ConfigError(f"{artifact.path} is not valid; run `harness lint`.\n{error}") from error


def _platform_file(project: Project, platform: str, name: str) -> Artifact:
    """Every platform declares its typemap and its overrides, even none (SPEC 8)."""
    artifact = project.artifacts.get(f"platforms/{platform}/{name}")
    if artifact is None:
        raise ConfigError(f"`platforms/{platform}/{name}` is missing; it is needed to render SQL.")
    return artifact


def _overrides(project: Project, platform: str) -> dict[str, str]:
    artifact = _platform_file(project, platform, "functions.yaml")
    try:
        return dict(FunctionOverrides.model_validate(artifact.data).functions)
    except ValidationError as error:
        raise ConfigError(f"{artifact.path} is not valid; run `harness lint`.\n{error}") from error


def _relation(project: Project, target: str, platform: str) -> str | None:
    """Return the relation of an input on its server for the platform, else None."""
    transform = project.by_id("transform").get(target)
    if transform is not None:
        output = transform.data.get("output") or {}
        contract = _contract(project, output.get("contract"))
        name = str(output.get("name", target))
    else:
        contract = _contract(project, target)
        objects = contract.get("schema") or [{}]
        name = str(objects[0].get("physicalName") or objects[0].get("name") or target)
    for server in contract.get("servers") or []:
        if _platform_of(server) == platform:
            parts = [server.get(field) for field in QUALIFIERS.get(platform, ())]
            return ".".join([*(str(part) for part in parts if part), name])
    # No server on this platform: the alias stays, for the binding to resolve (`transforms`).
    return None


def _platform_of(server: dict[str, Any]) -> str | None:
    kind = server.get("type")
    if kind == "custom":
        value = custom_property(server, "harness.platform")
        return value if isinstance(value, str) else None
    return kind if isinstance(kind, str) else None
