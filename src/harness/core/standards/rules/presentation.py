"""Presentation and workbook logic rules: PRS-001 and LGC-003 (SPEC 14, 39, 5.4.1)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from harness.core.artifacts.knowledge import Rule
from harness.core.loading import DocumentError, load_document
from harness.core.oracle import file_digest
from harness.core.project import Artifact
from harness.core.protection import main_state, reached
from harness.core.standards.registry import Context, Hit, at, mapping, rule
from harness.core.standards.rules.common import documents
from harness.core.workbook.items import PREFIX, items_of

WRONG_TRANSFORMS = "tests/golden/wrong_transforms"
LOGIC = frozenset({"mart", "refdata"})
SUFFIX = ".workbook.yaml"


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _presentation(manifest: Artifact) -> list[dict[str, Any]]:
    return [mapping(item) for item in _list(manifest.data.get("presentation"))]


def _bundles(context: Context, manifest: Artifact) -> Iterator[tuple[str, Artifact]]:
    """Yield the slug and artifact of every workbook bundle that the manifest lists."""
    legacy = mapping(manifest.data.get("legacy"))
    for entry in _list(legacy.get("workbooks")):
        path = f"{manifest.folder}/{entry}"
        artifact = context.project.artifacts.get(path)
        if artifact is not None and artifact.document is not None and str(entry).endswith(SUFFIX):
            yield Path(str(entry)).name.removesuffix(SUFFIX), artifact


def _needs_dispositions(manifest: Artifact) -> bool:
    state = main_state(manifest.data)
    analyzed = state is not None and reached(state, "analyzed")
    return analyzed or bool(_presentation(manifest))


@rule("PRS-001")
def dispositions(context: Context, item: Rule) -> Iterator[Hit]:
    """Every workbook item has a disposition, and the VBA exports a bundle lists are there."""
    if "manifest" in item.applies_to:
        for manifest in documents(context, "manifest"):
            if not _needs_dispositions(manifest):
                continue
            given = {str(entry.get("ref")) for entry in _presentation(manifest)}
            for slug, _ in _bundles(context, manifest):
                for ref in items_of(slug, _bundle_data(context, manifest, slug)):
                    if ref not in given:
                        yield Hit(
                            at(manifest, ("presentation",)),
                            {"detail": f"`{ref}` has no disposition in `presentation`."},
                            target=manifest.path,
                        )
    if "workbook_bundle" in item.applies_to:
        for bundle in documents(context, "workbook_bundle"):
            yield from _exports(context, bundle)


def _bundle_data(context: Context, manifest: Artifact, slug: str) -> dict[str, Any]:
    for name, artifact in _bundles(context, manifest):
        if name == slug:
            return mapping(artifact.data)
    return {}


def _exports(context: Context, bundle: Artifact) -> Iterator[Hit]:
    """A listed VBA export exists and has the recorded hash (D-049)."""
    vba = mapping(bundle.data.get("vba"))
    for index, export in enumerate(map(mapping, _list(vba.get("exports")))):
        path = str(export.get("path", ""))
        file = context.root / path
        location = at(bundle, ("vba", "exports", index))
        if not path or not file.is_file():
            detail = f"The VBA export `{path}` that the bundle lists does not exist."
            yield Hit(
                location,
                {"detail": detail},
                target=bundle.path,
                hint="Export the module again, or extract the workbook again.",
            )
        elif file_digest(file) != export.get("sha256"):
            detail = f"The VBA export `{path}` changed after the bundle was written."
            yield Hit(
                location,
                {"detail": detail},
                target=bundle.path,
                hint="Extract the workbook again, so its modules come from this text.",
            )


@rule("LGC-003")
def negative_tests(context: Context, item: Rule) -> Iterator[Hit]:
    """Workbook logic kept in a mart or as reference data has a wrong transform (Q-065)."""
    for manifest in documents(context, "manifest"):
        name = str(manifest.data.get("id", ""))
        covered = _covered(context.root, name)
        for index, entry in enumerate(_presentation(manifest)):
            ref = str(entry.get("ref", ""))
            if entry.get("disposition") in LOGIC and ref.startswith(PREFIX) and ref not in covered:
                detail = (
                    f"`{ref}` ({entry.get('disposition')}) has no wrong transform in "
                    f"`{WRONG_TRANSFORMS}/{name}/` that lists it in `covers`."
                )
                yield Hit(
                    at(manifest, ("presentation", index)), {"detail": detail}, target=manifest.path
                )


def _covered(root: Path, migration: str) -> set[str]:
    """Return what the wrong transforms of one migration cover."""
    folder = root / WRONG_TRANSFORMS / migration
    found: set[str] = set()
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        try:
            data = mapping(load_document(path).data)
        except DocumentError:
            continue
        if data.get("migration") == migration:
            found |= {str(ref) for ref in _list(data.get("covers"))}
    return found
