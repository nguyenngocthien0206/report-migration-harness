"""Checks that the place and name of a file agree with its content (SPEC 4.1)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from harness.core.layout import CONTRACT_FOLDERS, expected_paths
from harness.core.lint.findings import at_line, finding
from harness.core.lint.hints import suggestion
from harness.core.loading import DataPath
from harness.core.project import Artifact, custom_property
from harness.interfaces import Finding

RULE = "V2/layout"


@dataclass(frozen=True, slots=True)
class Match:
    """A field that must equal one part of the path. Part -1 is the file name without suffix."""

    field: str
    part: int
    what: str
    rule: str = RULE


MATCHES: dict[str, tuple[Match, ...]] = {
    "control_figure": (Match("source", 2, "folder"), Match("period", -1, "file name")),
    "function_overrides": (Match("platform", 1, "folder"),),
    "ingest": (Match("system", 1, "folder"),),
    "metric": (Match("id", -1, "file name"),),
    "pack": (Match("name", 1, "folder"),),
    "platform_profile": (Match("name", 1, "folder"),),
    "resources": (Match("env", 1, "folder"),),
    "signoff": (Match("gate", -1, "file name"),),
    "transform": (Match("layer", 1, "folder", "TRF-003"),),
    "typemap": (Match("platform", 1, "folder"),),
    "wave": (Match("id", -1, "file name"),),
}


def misplaced(path: str) -> Finding:
    """Return the finding for a file in a managed folder that matches no known place."""
    patterns = expected_paths(path)
    hint = f"Allowed here: {', '.join(patterns)}." if patterns else ""
    return at_line(path, None, RULE, "No artifact belongs at this path.", hint)


def check_layout(artifact: Artifact) -> Iterator[Finding]:
    """Yield disagreements between the path and the content of one artifact."""
    parts = artifact.path.split("/")
    stem = parts[-1].split(".")[0]
    for match in MATCHES.get(artifact.kind, ()):
        value = artifact.data.get(match.field)
        expected = stem if match.part == -1 else parts[match.part]
        if isinstance(value, str) and value != expected:
            yield finding(
                artifact,
                (match.field,),
                match.rule,
                f"`{match.field}` is `{value}`, but the {match.what} is `{expected}`.",
                f"Move the file, or change `{match.field}`.",
            )
    if artifact.kind == "manifest":
        yield from _check_migration_folder(artifact, "id", parts[1])
    elif artifact.kind in ("signoff", "evidence"):
        yield from _check_migration_folder(artifact, "migration", parts[1])
    elif artifact.kind == "product":
        yield from _check_product(artifact, parts[2])
    elif artifact.kind == "contract":
        yield from _check_contract(artifact, parts[2])


def _check_migration_folder(artifact: Artifact, field: str, folder: str) -> Iterator[Finding]:
    name = artifact.data.get(field)
    if isinstance(name, str) and not folder.startswith(f"{name}-"):
        message = f"`{field}` is `{name}`, but the folder is `{folder}`."
        hint = f"The folder of `{name}` is called `{name}-<slug>`."
        yield finding(artifact, (field,), RULE, message, hint)


def _check_product(artifact: Artifact, folder: str) -> Iterator[Finding]:
    name = artifact.data.get("id")
    if folder not in ("legacy", "target"):
        message = f"Products live in `legacy` or `target`, not in `{folder}`."
        yield finding(artifact, (), RULE, message, "Move the file.")
    elif isinstance(name, str) and not name.startswith(f"{folder}."):
        message = f"Product `{name}` is in the folder `{folder}`."
        yield finding(artifact, ("id",), RULE, message, f"Its id must start with `{folder}.`.")


def _check_contract(artifact: Artifact, folder: str) -> Iterator[Finding]:
    """A contract says its kind three times: in its folder, its id and `harness.kind`."""
    expected = CONTRACT_FOLDERS.get(folder)
    if expected is None:
        hint = suggestion(folder, CONTRACT_FOLDERS, "Contract folders")
        yield finding(artifact, (), RULE, f"`{folder}` is not a contract folder.", hint)
        return
    kind = custom_property(artifact.data, "harness.kind")
    if kind is None:
        hint = f"Add the custom property `harness.kind` with value `{expected}`."
        yield finding(artifact, (), "CON-009", "`harness.kind` is missing.", hint)
    elif kind != expected:
        right = next((name for name, value in CONTRACT_FOLDERS.items() if value == kind), None)
        yield finding(
            artifact,
            _kind_path(artifact),
            "CON-009",
            f"`harness.kind` is `{kind}`, but the folder `{folder}` holds `{expected}` contracts.",
            f"Move the file to `catalog/contracts/{right}/`." if right else f"Use `{expected}`.",
        )
    name = artifact.data.get("id")
    if isinstance(name, str) and name.split(".")[0] in CONTRACT_FOLDERS.values():
        prefix = name.split(".")[0]
        if prefix != expected:
            message = f"Contract `{name}` is in the folder `{folder}`, which holds `{expected}.*`."
            hint = f"Move the file, or start the id with `{expected}.`."
            yield finding(artifact, ("id",), "CON-009", message, hint)


def _kind_path(artifact: Artifact) -> DataPath:
    for index, entry in enumerate(artifact.data["customProperties"]):
        if isinstance(entry, dict) and entry.get("property") == "harness.kind":
            return ("customProperties", index, "value")
    return ("customProperties",)
