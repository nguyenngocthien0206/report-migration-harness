"""Put the output of an extractor into the migration it belongs to (SPEC 6.2, 9)."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harness.core.inventory.plan import FIRST_STATE
from harness.core.lint import check_artifact
from harness.core.loading import read_text
from harness.core.oracle import file_digest
from harness.core.project import Artifact, Project
from harness.core.protection import main_state
from harness.core.writing import parsed, write_bytes
from harness.errors import CheckFailedError
from harness.interfaces import Extractor

BUNDLE = "legacy/bundle.yaml"
_TIME = re.compile(rb"^extracted_at: .*$", re.M)


@dataclass(frozen=True, slots=True)
class Extraction:
    """The result of `harness extract`."""

    id: str
    files: list[str]
    changed: list[str]
    parse_status: str
    needs_human_review: bool
    review: list[str]


def extract(project: Project, manifest: Artifact, extractor: Extractor) -> Extraction:
    """Write the bundle of a migration. Equal input changes no file."""
    state = main_state(manifest.data)
    if state != FIRST_STATE:
        raise CheckFailedError(
            f"The migration is in state `{state}`, where the legacy side is protected. "
            f"A human can move it back to `{FIRST_STATE}` with `harness state set`."
        )
    legacy, name = manifest.data["legacy"], manifest.data["id"]
    folder = project.root / manifest.folder / "legacy"
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary) / manifest.folder / "legacy"
        if folder.is_dir():
            shutil.copytree(folder, work)
        work.mkdir(parents=True, exist_ok=True)
        old = work / "bundle.yaml"
        previous = old.read_bytes() if old.is_file() else b""
        stale = _definitions_of(parsed(previous.decode("utf-8", "replace")))
        bundle = extractor.extract(legacy["object"], work)
        stale -= _definitions_of(bundle)
        for file in stale:
            (work / file).unlink(missing_ok=True)
        _keep_time(old, previous)
        _check(Path(temporary), manifest.folder)
        written = {
            path.relative_to(work).as_posix(): path.read_bytes()
            for path in sorted((*work.glob("*.sql"), old))
        }
    text = _with_bundle(project.root / manifest.path, manifest)
    changed = [
        f"legacy/{file}" for file, data in written.items() if write_bytes(folder / file, data)
    ]
    for file in sorted(stale):
        if (folder / file).is_file():
            (folder / file).unlink()
            changed.append(f"legacy/{file}")
    if text is not None and write_bytes(project.root / manifest.path, text):
        changed.append("migration.yaml")
    return Extraction(
        id=name,
        files=[f"{manifest.folder}/legacy/{file}" for file in written],
        changed=[f"{manifest.folder}/{file}" for file in changed],
        parse_status=str(bundle.get("parse_status")),
        needs_human_review=bool(bundle.get("needs_human_review")),
        review=list(extractor.review(legacy["object"])),
    )


def _definitions_of(bundle: Any) -> set[str]:
    """Return the names of the definition files that go with a bundle."""
    lineage = bundle.get("lineage") if isinstance(bundle, dict) else None
    names = [
        name
        for key in ("depends_on", "upstream_chain")
        for name in (lineage.get(key) if isinstance(lineage, dict) else None) or ()
    ]
    return {f"{name.rpartition('.')[2]}.sql" for name in names if isinstance(name, str)}


def _keep_time(bundle: Path, previous: bytes) -> None:
    """Keep the time of the last run when nothing else is different."""
    content = bundle.read_bytes() if bundle.is_file() else b""
    old = _TIME.search(previous)
    if old and _TIME.sub(b"", content) == _TIME.sub(b"", previous):
        bundle.write_bytes(previous)


def _check(root: Path, folder: str) -> None:
    """Refuse a bundle that does not fit the schema or its definition file."""
    files = [path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()]
    part = Project.build(root, files, lambda path: read_text(root / path))
    bundle = part.artifacts[f"{folder}/{BUNDLE}"]
    problems = [
        f"{found.location}: {found.message}"
        for found in check_artifact(part, bundle)
        if found.severity == "error"
    ]
    if not problems:
        item = bundle.data["object"]
        file = item["definition_file"]
        if file_digest(root / folder / file) != item["definition_sha256"]:
            problems.append(f"`definition_sha256` is not the hash of `{file}`.")
    if problems:
        raise CheckFailedError("The bundle is not valid:\n- " + "\n- ".join(problems))


def _with_bundle(path: Path, manifest: Artifact) -> bytes | None:
    """Return the manifest text with `legacy.bundle`. Comments and layout stay as they are."""
    legacy: dict[str, Any] = manifest.data["legacy"]
    if legacy.get("bundle") == BUNDLE:
        return None
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    document = manifest.document
    changed = None
    place = "bundle" if "bundle" in legacy else "dataset"
    number = document.line(("legacy", place)) if document else None
    match = re.match(rf"^(\s+){place}:", lines[number - 1]) if number else None
    if number and match:
        line = f"{match[1]}bundle: {BUNDLE}{newline}"
        if place == "bundle":
            lines[number - 1] = line
        else:
            lines.insert(number, line)
        changed = "".join(lines)
    if changed is None or parsed(changed) != {
        **manifest.data,
        "legacy": {**legacy, "bundle": BUNDLE},
    }:
        raise CheckFailedError(f"{manifest.path}: add `bundle: {BUNDLE}` below `legacy:` first.")
    return changed.encode("utf-8")
