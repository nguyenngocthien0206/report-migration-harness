"""Legacy rules: LGC-001 and LGC-002 (SPEC 14, 6.6, 5.3)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.legacy_oracle.dialects import DIALECTS
from harness.core.project import CONFIG, Artifact
from harness.core.standards.registry import Context, Hit, at, mapping, rule
from harness.core.standards.rules.common import documents


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _bundle(context: Context, manifest: Artifact) -> dict[str, Any] | None:
    """The object bundle that the manifest names, when it can be read."""
    name = mapping(manifest.data.get("legacy")).get("bundle")
    if not isinstance(name, str):
        return None
    artifact = context.project.artifacts.get(f"{manifest.folder}/{name}")
    return mapping(artifact.data) if artifact is not None and artifact.document else None


def _features(bundle: dict[str, Any]) -> list[str]:
    """The procedural features found in the definition, as `kind: where`."""
    found = []
    for kind, value in sorted(mapping(bundle.get("procedural_features")).items()):
        if isinstance(value, list) and value:
            found.append(f"{kind}: {', '.join(map(str, value))}")
        elif value is True:
            found.append(kind)
    return found


def _dialect(context: Context, system: Any) -> str | None:
    config = context.project.artifacts.get(CONFIG)
    connections = mapping(mapping(config.data if config else {}).get("connections"))
    dialect = mapping(connections.get(system)).get("dialect")
    return dialect if isinstance(dialect, str) else None


@rule("LGC-001")
def emulations(context: Context, item: Rule) -> Iterator[Hit]:
    """Objects with procedural features are emulated by one reviewed SELECT, or run live."""
    for manifest in documents(context, "manifest"):
        legacy = mapping(manifest.data.get("legacy"))
        oracle = mapping(legacy.get("oracle"))
        bundle = _bundle(context, manifest)
        if not oracle or bundle is None:
            continue
        name = legacy.get("object", "the object")
        file = oracle.get("emulation")
        features = _features(bundle)
        if oracle.get("mode") == "emulated" and features and not file:
            detail = (
                f"`{name}` has procedural features ({'; '.join(features)}), "
                "but `legacy.oracle.emulation` names no reviewed emulation."
            )
            yield Hit(at(manifest, ("legacy", "oracle", "mode")), {"detail": detail}, manifest.path)
        if isinstance(file, str) and file:
            yield from _emulation(context, manifest, legacy, file)


def _emulation(
    context: Context, manifest: Artifact, legacy: dict[str, Any], file: str
) -> Iterator[Hit]:
    where = at(manifest, ("legacy", "oracle", "emulation"))
    path = (context.root / manifest.folder / file).resolve()
    folder = (context.root / manifest.folder).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        detail = f"`legacy.oracle.emulation` names `{file}`, which is not in the migration folder."
        yield Hit(where, {"detail": detail}, manifest.path)
        return
    dialect = DIALECTS.get(_dialect(context, legacy.get("system")) or "")
    if dialect is None:
        detail = f"`{file}`: the legacy dialect has no emulation; use oracle mode `live`."
        yield Hit(where, {"detail": detail}, manifest.path)
        return
    problem = dialect.emulation_problem(path.read_text(encoding="utf-8"))
    if problem is not None:
        yield Hit(where, {"detail": f"`{file}`: {problem}."}, manifest.path)


@rule("LGC-002")
def upstream(context: Context, item: Rule) -> Iterator[Hit]:
    """Every ETL procedure upstream of the object has a decision in `legacy.upstream`."""
    for manifest in documents(context, "manifest"):
        legacy = mapping(manifest.data.get("legacy"))
        bundle = _bundle(context, manifest)
        if bundle is None:
            continue
        decided = {
            str(entry.get("object", "")).lower()
            for entry in map(mapping, _list(legacy.get("upstream")))
            if entry.get("decision")
        }
        for name in _list(mapping(bundle.get("lineage")).get("upstream_chain")):
            if str(name).lower() not in decided:
                detail = (
                    f"`{name}` runs before `{legacy.get('object')}` but has no decision "
                    "(transform, ingest_output or drop) in `legacy.upstream`."
                )
                yield Hit(at(manifest, ("legacy", "upstream")), {"detail": detail}, manifest.path)
