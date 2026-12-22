"""Product, ingestion and transform rules: PRD-004, ING-002, ING-003, TRF-002 to TRF-005."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.naming import snake
from harness.core.project import Artifact
from harness.core.standards.registry import Context, Hit, items, mapping, rule, text
from harness.core.standards.rules.common import documents, hit, objects, primary_key, products
from harness.core.standards.rules.wrapped import from_lint


@rule("PRD-004")
def legacy_status(context: Context, item: Rule) -> Iterator[Hit]:
    """Legacy products are deprecated or retired."""
    allowed = [str(value) for value in items(item, "allowed")] or ["deprecated", "retired"]
    for product, _ in products(context, item):
        status = product.data.get("status")
        if status not in allowed:
            path = ("status",) if "status" in product.data else ()
            name = product.data.get("id", product.path)
            yield hit(product, path, product=name, status=status, allowed=", ".join(allowed))


def _connections(context: Context) -> dict[str, Any]:
    for config in documents(context, "config"):
        found = config.data.get("connections")
        if isinstance(found, dict):
            return found
    return {}


@rule("ING-002")
def cursor_and_key(context: Context, item: Rule) -> Iterator[Hit]:
    """Incremental loads have a cursor; merges have a primary key."""
    connections = _connections(context)
    for spec in documents(context, "ingest"):
        load = mapping(spec.data.get("load"))
        source = mapping(spec.data.get("source"))
        connection = connections.get(str(source.get("connection")), {})
        kind = connection.get("type") if isinstance(connection, dict) else None
        name = spec.data.get("id", spec.path)
        if load.get("mode") == "incremental" and kind != "file" and not _has_cursor(load, source):
            yield hit(
                spec, ("load", "mode"), spec=name, problem="`mode: incremental` has no cursor"
            )
        if load.get("strategy") == "merge" and not load.get("primary_key"):
            problem = "`strategy: merge` has no `load.primary_key`"
            yield hit(spec, ("load", "strategy"), spec=name, problem=problem)


def _has_cursor(load: dict[str, Any], source: dict[str, Any]) -> bool:
    cursor = load.get("cursor")
    if isinstance(cursor, dict) and text(cursor.get("column")):
        return True
    incremental = source.get("incremental")
    return isinstance(incremental, dict) and bool(text(incremental.get("cursor_field")))


def _columns(contract: Artifact | None) -> list[str]:
    if contract is None:
        return []
    for _, obj in objects(contract):
        props = obj.get("properties") or []
        return [str(p.get("name")) for p in props if isinstance(p, dict) and p.get("name")]
    return []


@rule("ING-003")
def landing_columns(context: Context, item: Rule) -> Iterator[Hit]:
    """The landing contract has exactly the loaded source columns, renamed by the naming rule."""
    contracts = context.project.by_id("contract")
    for spec in documents(context, "ingest"):
        source = mapping(spec.data.get("source"))
        landing = mapping(spec.data.get("landing"))
        load = mapping(spec.data.get("load"))
        system = contracts.get(str(source.get("contract")))
        target = contracts.get(str(landing.get("contract")))
        if system is None or target is None or system.document is None:
            continue  # TRF-001 and ING-001 report missing contracts
        naming = mapping(landing.get("naming"))
        keep = naming.get("column_case") == "keep"
        chosen = mapping(load.get("columns"))
        include, exclude = chosen.get("include", "all"), set(chosen.get("exclude") or [])
        wanted = [
            column if keep else snake(column)
            for column in _columns(system)
            if column not in exclude and (include == "all" or column in include)
        ]
        have = _columns(target)
        name = spec.data.get("id", spec.path)
        for column in sorted(set(wanted) - set(have)):
            problem = f"landing contract has no column `{column}`"
            yield hit(spec, ("landing", "contract"), spec=name, problem=problem)
        for column in sorted(set(have) - set(wanted)):
            problem = f"no loaded source column gives landing column `{column}`"
            yield hit(spec, ("landing", "contract"), spec=name, problem=problem)


def _manifest_inputs(context: Context) -> dict[str, set[str]]:
    """The `target.inputs` of each migration by its mart transform id."""
    found: dict[str, set[str]] = {}
    for manifest in documents(context, "manifest"):
        target = manifest.data.get("target")
        if isinstance(target, dict) and isinstance(target.get("transform"), str):
            inputs = target.get("inputs")
            found.setdefault(target["transform"], set()).update(
                str(value) for value in (inputs if isinstance(inputs, list) else [])
            )
    return found


@rule("TRF-002")
def mart_inputs(context: Context, item: Rule) -> Iterator[Hit]:
    """Marts read only `in.*` contracts listed in `target.inputs` of their migration."""
    prefix = str(item.params.get("prefix", "in."))
    listed = _manifest_inputs(context)
    for spec in documents(context, "transform"):
        if spec.data.get("layer") != "mart" or not isinstance(spec.data.get("inputs"), dict):
            continue
        allowed = listed.get(str(spec.data.get("id")))
        for alias, value in spec.data["inputs"].items():
            values = {"transform": spec.data.get("id"), "input": value}
            if not str(value).startswith(prefix):
                problem = f"which is not an `{prefix}*` contract"
                yield hit(spec, ("inputs", alias), **values, problem=problem)
            elif allowed is not None and value not in allowed:
                problem = "which is not in `target.inputs` of its migration"
                yield hit(spec, ("inputs", alias), **values, problem=problem)


@rule("TRF-003")
def layer_prefix(context: Context, item: Rule) -> Iterator[Hit]:
    """The folder matches the layer (lint), and the relation name has the layer prefix."""
    yield from from_lint(context, item.id)
    prefixes = item.params.get("prefixes", {})
    for spec in documents(context, "transform"):
        output = mapping(spec.data.get("output"))
        prefix = prefixes.get(str(spec.data.get("layer"))) if isinstance(prefixes, dict) else None
        name = output.get("name")
        if isinstance(prefix, str) and isinstance(name, str) and not name.startswith(prefix):
            detail = (
                f"Relation `{name}` of layer {spec.data.get('layer')} must start with `{prefix}`."
            )
            yield hit(spec, ("output", "name"), detail=detail)


@rule("TRF-004")
def grain(context: Context, item: Rule) -> Iterator[Hit]:
    """`grain` is declared and equals the primary key of the output contract."""
    contracts = context.project.by_id("contract")
    for spec in documents(context, "transform"):
        name = spec.data.get("id", spec.path)
        declared = spec.data.get("grain")
        if not isinstance(declared, list) or not declared:
            yield hit(spec, (), transform=name, problem="`grain` is not declared")
            continue
        output = mapping(spec.data.get("output"))
        contract = contracts.get(str(output.get("contract")))
        key = next((primary_key(obj) for _, obj in objects(contract)), []) if contract else []
        if contract is not None and sorted(map(str, declared)) != sorted(key):
            problem = (
                f"grain ({', '.join(map(str, declared))}) differs from the primary key "
                f"({', '.join(key) or 'none'}) of {output.get('contract')}"
            )
            yield hit(spec, ("grain",), transform=name, problem=problem)


@rule("TRF-005")
def incremental(context: Context, item: Rule) -> Iterator[Hit]:
    """Incremental transforms declare a unique key and a cursor."""
    for spec in documents(context, "transform"):
        if spec.data.get("materialization") != "incremental":
            continue
        settings = mapping(spec.data.get("incremental"))
        missing = [
            label
            for label, present in (
                ("`incremental.unique_key`", bool(settings.get("unique_key"))),
                ("`incremental.cursor`", isinstance(settings.get("cursor"), dict)),
            )
            if not present
        ]
        if missing:
            path = ("incremental",) if "incremental" in spec.data else ("materialization",)
            yield hit(spec, path, transform=spec.data.get("id"), missing=" and ".join(missing))
