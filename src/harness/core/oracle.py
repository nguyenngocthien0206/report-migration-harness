"""`oracle_hash`: proof that the truth a migration is graded against did not change (SPEC 9)."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

from harness.core.artifacts.migration import STATES
from harness.core.loading import DataPath, DocumentError, decode
from harness.core.project import Artifact, Project, files_of, find, texts
from harness.core.protection import MANIFEST_BLOCKS, main_state, reached, used_recons
from harness.errors import CheckFailedError, ConfigError

RECORDED_IN = ("analyzed", "specified")


class Record(NamedTuple):
    """An approval of the oracle: its history entry, the state, and the hash if there is one."""

    entry: int | None
    state: str
    value: str | None


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def text_digest(text: str) -> str:
    """Hash text that has LF line endings."""
    return _digest(text.encode())


def file_digest(path: Path) -> str:
    """Hash text with LF line endings, so that a checkout on another system gives the same."""
    try:
        content = path.read_bytes()
    except OSError:
        return "missing"
    return content_digest(content)


def content_digest(content: bytes) -> str:
    """Hash the bytes of a file as `file_digest` does: text with LF line endings."""
    try:
        return _digest(decode(content).encode())
    except DocumentError:
        return _digest(content)


def find_migration(project: Project, name: str) -> Artifact:
    """Return the manifest of a migration."""
    manifests = project.named("manifest", name)
    if len(manifests) > 1:
        paths = ", ".join(manifest.path for manifest in manifests)
        raise CheckFailedError(f"Two migrations have the id `{name}`: {paths}. Remove one.")
    if not manifests:
        known = ", ".join(sorted(project.ids("manifest"))) or "none"
        raise ConfigError(f"There is no migration `{name}`. Known: {known}.")
    return manifests[0]


def _parts(project: Project, manifest: Artifact, state: str) -> Iterator[tuple[str, str]]:
    """Yield name and hash of every protected part. Names do not depend on the folder name."""
    root = project.root

    def contract(pattern: str) -> Iterator[tuple[str, str]]:
        for name in texts(manifest.data, pattern):
            files = [artifact.path for artifact in project.named("contract", name)]
            if not files:
                yield f"contract:{name}", "missing"
            for file in files:
                yield f"contract:{name}", file_digest(root / file)

    folder = f"{manifest.folder}/"
    for path in project.files:
        if path.startswith(f"{folder}legacy/"):
            yield f"file:{path.removeprefix(folder)}", file_digest(root / path)
    yield from contract("legacy.contract")
    if reached(state, "specified"):
        yield from contract("target.contract")
        for recon in used_recons(project, manifest):
            yield f"recon:{recon.data['id']}", file_digest(root / recon.path)
            for side in ("left.ref", "right.ref"):
                for path in files_of(recon.data, side):
                    if path.startswith("reconciliations/"):
                        yield f"control_figure:{path}", file_digest(root / path)
    for block, since in MANIFEST_BLOCKS.items():
        if reached(state, since):
            values = [value for _, value in find(manifest.data, block)]
            yield f"manifest:{block}", _digest(_canonical(values))


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def oracle_hash(project: Project, migration: str | Artifact, state: str) -> str:
    """Return the hash of everything that is protected in a state."""
    if isinstance(migration, str):
        migration = find_migration(project, migration)
    parts = set(_parts(project, migration, state))
    # Escaped, so that a file name with a line break cannot stand for two files.
    lines = [(name.replace("\\", "\\\\").replace("\n", "\\n"), digest) for name, digest in parts]
    listing = "".join(f"{digest}  {name}\n" for name, digest in sorted(lines))
    return f"sha256:{_digest(listing.encode())}"


def recorded_hash(manifest: Artifact) -> Record | None:
    """Return the last approval that still holds, or None before the first one.

    Only entering a state from an earlier one approves the oracle. Moving back to it does not.
    """
    current = main_state(manifest.data)
    if current is None or not reached(current, "analyzed"):
        return None
    needed = "specified" if reached(current, "specified") else "analyzed"
    found = Record(None, needed, None)
    before = None
    history = manifest.data.get("history")
    for index, entry in enumerate(history if isinstance(history, list) else []):
        state = entry.get("to") if isinstance(entry, dict) else None
        if not isinstance(state, str) or state not in STATES:
            continue
        entered = before is None or not reached(before, state)
        if state in RECORDED_IN and entered and reached(current, state):
            value = entry.get("oracle_hash")
            found = Record(index, state, value if isinstance(value, str) else None)
        before = state
    # After a new analysis the old specification no longer counts.
    return found if found.state == needed else Record(None, needed, None)


def outside_legacy(project: Project, manifest: Artifact) -> Iterator[tuple[DataPath, str]]:
    """Yield parts of the legacy side that nothing protects, as field and reason."""
    home = f"{manifest.folder}/legacy"

    def outside(name: str) -> bool:
        path = os.path.normpath(f"{manifest.folder}/{name}")
        # `.DS_Store` is the one name that the hash leaves out.
        return not path.startswith(f"{home}/") or path.endswith("/.DS_Store")

    for pattern in (
        "legacy.bundle",
        "legacy.workbooks.*",
        "legacy.oracle.emulation",
        "legacy.oracle.snapshot",
    ):
        for path, name in find(manifest.data, pattern):
            if isinstance(name, str) and outside(name):
                yield path, f"`{name}` is not a protected file of `{home}/`."
    for path, name in find(manifest.data, "legacy.bundle"):
        bundle = project.artifacts.get(os.path.normpath(f"{manifest.folder}/{name}"))
        for file in texts(bundle.data if bundle else {}, "object.definition_file"):
            if outside(file):
                yield path, f"Its `definition_file` `{file}` is not a protected file of `{home}/`."
    below = [
        Path(folder) / name
        for folder, folders, files in os.walk(project.root / home)
        for name in sorted([*folders, *files])
    ]
    for path_on_disk in (project.root / manifest.folder, project.root / home, *below):
        if path_on_disk.is_symlink():
            where = path_on_disk.relative_to(project.root).as_posix()
            yield ("legacy",), f"`{where}` is a link. Put the files themselves there."
