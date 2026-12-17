"""`oracle_hash`: proof that the truth a migration is graded against did not change (SPEC 9)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from harness.core.loading import DocumentError, decode
from harness.core.project import Artifact, Project, find, texts
from harness.core.protection import MANIFEST_BLOCKS, main_state, reached, used_recons
from harness.errors import ConfigError

RECORDED_IN = ("analyzed", "specified")


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _file_digest(path: Path) -> str:
    """Hash text with LF line endings, so that a checkout on another system gives the same."""
    try:
        content = path.read_bytes()
    except OSError:
        return "missing"
    try:
        return _digest(decode(content).encode())
    except DocumentError:
        return _digest(content)


def find_migration(project: Project, name: str) -> Artifact:
    """Return the manifest of a migration."""
    manifest = project.by_id("manifest").get(name)
    if manifest is None:
        known = ", ".join(sorted(project.ids("manifest"))) or "none"
        raise ConfigError(f"There is no migration `{name}`. Known: {known}.")
    return manifest


def _parts(project: Project, manifest: Artifact, state: str) -> Iterator[tuple[str, str]]:
    """Yield name and hash of every protected part. Names do not depend on the folder name."""
    root = project.root

    def contract(pattern: str) -> Iterator[tuple[str, str]]:
        for name in texts(manifest.data, pattern):
            artifact = project.by_id("contract").get(name)
            yield f"contract:{name}", _file_digest(root / artifact.path) if artifact else "missing"

    folder = f"{manifest.folder}/"
    for path in project.files:
        if path.startswith(f"{folder}legacy/"):
            yield f"file:{path.removeprefix(folder)}", _file_digest(root / path)
    yield from contract("legacy.contract")
    if reached(state, "specified"):
        yield from contract("target.contract")
        for recon in used_recons(project, manifest):
            yield f"recon:{recon.data['id']}", _file_digest(root / recon.path)
            for side in ("left.ref", "right.ref"):
                for path in texts(recon.data, side):
                    if path.startswith("reconciliations/"):
                        yield f"control_figure:{path}", _file_digest(root / path)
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
    listing = "".join(f"{digest}  {name}\n" for name, digest in sorted(parts))
    return f"sha256:{_digest(listing.encode())}"


def recorded_hash(manifest: Artifact) -> tuple[int, str, str] | None:
    """Return index, state and hash of the last record that still holds in the current state."""
    current = main_state(manifest.data)
    history = manifest.data.get("history")
    entries = list(enumerate(history if isinstance(history, list) else []))
    for index, entry in reversed(entries):
        if not isinstance(entry, dict) or current is None:
            continue
        state, value = entry.get("to"), entry.get("oracle_hash")
        if state in RECORDED_IN and isinstance(value, str) and reached(current, state):
            return index, state, value
    return None
