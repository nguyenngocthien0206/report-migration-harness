"""Checks of contracts and products that the official schemas do not make (SPEC 5.1, Appendix A)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from pydantic import ValidationError

from harness.core.artifacts.base import ContractId
from harness.core.lint.findings import finding, schema_rule
from harness.core.lint.hints import suggestion
from harness.core.loading import DataPath
from harness.core.project import Artifact, custom_property, find
from harness.core.properties import PROPERTIES, FoundProperty, harness_properties
from harness.interfaces import Finding

# Kinds whose servers are target platforms. `sys` and `legacy` name the source system (D-045).
PLATFORM_KINDS = ("land", "in", "mart", "ref")
CONTRACT_ID = re.compile(ContractId.__value__.__metadata__[0].pattern)


def contract_kind(contract: Artifact) -> str:
    """Return the kind of a contract, read from its id."""
    return str(contract.data.get("id", "")).split(".")[0]


def server_platform(server: Any) -> str | None:
    """Return the platform of a server: its type, or `harness.platform` when it is custom."""
    if not isinstance(server, dict):
        return None
    kind = server.get("type")
    platform = custom_property(server, "harness.platform") if kind == "custom" else kind
    return platform if isinstance(platform, str) else None


def platform_path(server: Any) -> DataPath:
    """Return where a server names its platform."""
    for found in harness_properties(server, "server"):
        if found.key == "harness.platform":
            return (*found.path, "value")
    return ("type",)


def check_standard_document(artifact: Artifact) -> Iterator[Finding]:
    """Yield problems with ids, servers and `harness.*` properties."""
    if artifact.kind == "contract":
        name = artifact.data.get("id")
        if isinstance(name, str) and not CONTRACT_ID.search(name):
            message = f"Contract id `{name}` is not `<kind>.<domain>.<name>`."
            hint = "Kinds: sys, land, in, legacy, mart, ref. Names are lower case."
            yield finding(artifact, ("id",), "CON-011", message, hint)
        yield from _check_servers(artifact)
        if contract_kind(artifact) == "land":
            yield from _check_physical(artifact)
    yield from _check_properties(artifact)


def _check_servers(contract: Artifact) -> Iterator[Finding]:
    for path, server in find(contract.data, "servers.*"):
        if not isinstance(server, dict):
            continue
        platform = custom_property(server, "harness.platform")
        if platform is not None and server.get("type") != "custom":
            message = "`harness.platform` is only for servers with `type: custom`."
            hint = "Remove it: the type already names the platform."
            yield finding(contract, path, "CON-001", message, hint)
        if (
            platform is None
            and server.get("type") == "custom"
            and contract_kind(contract) in PLATFORM_KINDS
        ):
            message = "A custom server does not say which platform it is."
            hint = "Add the custom property `harness.platform` to the server."
            yield finding(contract, path, "CON-001", message, hint)


def _check_physical(contract: Artifact) -> Iterator[Finding]:
    """Check the columns of `harness.physical`, the only place for physical design (SPEC 31)."""
    for path, column in find(contract.data, "schema.*.properties.*"):
        for key in ("partitioned", "partitionKeyPosition"):
            if isinstance(column, dict) and key in column:
                message = f"`{key}` is not used in landing contracts."
                hint = "Use `partition_by` in the custom property `harness.physical`."
                yield finding(contract, (*path, key), "CON-001", message, hint)
    columns = [str(name) for _, name in find(contract.data, "schema.*.properties.*.name")]
    for found in harness_properties(contract.data, "contract"):
        if found.key != "harness.physical":
            continue
        for pattern in ("partition_by.*.column", "cluster_by.*", "sort_by.*"):
            for path, name in find(found.value, pattern):
                if isinstance(name, str) and name not in columns:
                    message = f"`harness.physical` names the unknown column `{name}`."
                    where = (*found.path, "value", *path)
                    hint = suggestion(name, columns, "Columns")
                    yield finding(contract, where, "CON-001", message, hint)


def _check_properties(artifact: Artifact) -> Iterator[Finding]:
    rule = schema_rule(artifact.kind)
    root: Any = artifact.kind
    seen: set[tuple[DataPath, str]] = set()
    for found in harness_properties(artifact.data, root):
        spec = PROPERTIES.get(found.key)
        where = (*found.path, "property")
        if spec is None:
            hint = suggestion(found.key, PROPERTIES, "Known properties")
            yield finding(artifact, where, rule, f"Unknown property `{found.key}`.", hint)
            continue
        if (found.path[:-1], found.key) in seen:
            yield finding(artifact, where, rule, f"`{found.key}` is set twice.", "Keep one.")
        seen.add((found.path[:-1], found.key))
        kind = contract_kind(artifact)
        if spec.place != found.place:
            message = f"`{found.key}` belongs on a {spec.place}, not here."
            yield finding(artifact, where, rule, message, f"Move it to the {spec.place}.")
        elif spec.contract_kinds and kind not in spec.contract_kinds:
            message = f"`{found.key}` is not used in `{kind}` contracts."
            hint = f"Only for: {', '.join(spec.contract_kinds)}."
            yield finding(artifact, where, rule, message, hint)
        else:
            yield from _check_value(artifact, found, rule)


def _check_value(artifact: Artifact, found: FoundProperty, rule: str) -> Iterator[Finding]:
    try:
        PROPERTIES[found.key].value.validate_json(json.dumps(found.value), strict=True)
    except ValidationError as error:
        details = error.errors(include_url=False)
        messages = dict.fromkeys(
            " ".join([*(f"`{part}`:" for part in item["loc"]), item["msg"]]) for item in details
        )
        text = f"Wrong value for `{found.key}`: {'; '.join(messages)}."
        yield finding(artifact, (*found.path, "value"), rule, text, "See SPEC Appendix A.")
