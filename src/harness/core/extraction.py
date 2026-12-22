"""Put the output of an extractor into the migration it belongs to (SPEC 6.2, 9)."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from harness.core.inventory.plan import FIRST_STATE, read_inventory
from harness.core.inventory.workbooks import linked_to
from harness.core.lint import check_artifact
from harness.core.loading import read_text
from harness.core.oracle import file_digest
from harness.core.project import Artifact, Project
from harness.core.protection import main_state
from harness.core.workbook.names import FOLDER, bundle_path
from harness.core.writing import parsed, write_bytes
from harness.errors import CheckFailedError, ConfigError
from harness.interfaces import Extractor

BUNDLE = "legacy/bundle.yaml"
_TIME = re.compile(rb"^extracted_at: .*$", re.M)


@dataclass(frozen=True, slots=True)
class Extraction:
    """The result of `harness extract`."""

    id: str
    files: list[str]
    changed: list[str]
    removed: list[str]
    parse_status: str
    needs_human_review: bool
    review: list[str]


def extract(
    project: Project, manifest: Artifact, extractor: Extractor, workbooks: Any = None
) -> Extraction:
    """Write the bundle of a migration and of the workbooks that read its object.

    `workbooks` is the workbook extractor; without it, or without a workbook scan, no workbook
    bundle is written. Equal input changes no file.
    """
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
        before = {path.name for path in work.glob("*.sql")}
        bundle = extractor.extract(legacy["object"], work)
        # The extractor removes the definitions that it wrote before and that nothing uses now.
        stale = before - {path.name for path in work.glob("*.sql")}
        books = _workbooks(project.root, str(legacy["object"]), workbooks, work)
        stale |= {f"{FOLDER.removeprefix('legacy/')}/{name}" for name in books.stale}
        _keep_time(old, previous)
        _check(Path(temporary), manifest.folder, books.written)
        written = {
            path.relative_to(work).as_posix(): path.read_bytes()
            for path in sorted((*work.glob("*.sql"), old, *(work / p for p in books.written)))
        }
    text = _with_bundle(project.root / manifest.path, manifest, books.listed)
    changed = [
        f"legacy/{file}" for file, data in written.items() if write_bytes(folder / file, data)
    ]
    for file in sorted(stale):
        (folder / file).unlink(missing_ok=True)
    review = [*extractor.review(legacy["object"]), *books.review]
    if text is not None and write_bytes(project.root / manifest.path, text):
        changed.append("migration.yaml")
    return Extraction(
        id=name,
        files=[f"{manifest.folder}/legacy/{file}" for file in written],
        changed=[f"{manifest.folder}/{file}" for file in changed],
        removed=[f"{manifest.folder}/legacy/{file}" for file in sorted(stale)],
        parse_status=str(bundle.get("parse_status")),
        needs_human_review=bool(bundle.get("needs_human_review")),
        review=review,
    )


@dataclass(slots=True)
class _Books:
    """The workbook bundles of one extract."""

    written: list[str]  # relative to the legacy folder
    listed: list[str] | None  # for `legacy.workbooks`; None when workbooks were not scanned
    stale: list[str]
    review: list[str]


def _workbooks(root: Path, name: str, reader: Any, work: Path) -> _Books:
    """Write the bundle of every scanned workbook that reads the object (SPEC 6.1, 6.4)."""
    try:
        scanned = read_inventory(root).get("workbooks")
    except ConfigError:
        scanned = None
    if reader is None or not isinstance(scanned, list):
        return _Books([], None, [], [])
    folder = work / FOLDER.removeprefix("legacy/")
    before = {path.name for path in folder.glob("*.workbook.yaml") if _generated(path)}
    written, review = [], []
    for item in linked_to(scanned, name):
        file = str(item["file"])
        reader.extract(file, folder)
        written.append(bundle_path(file).removeprefix("legacy/"))
        review += reader.review(file)
    names = {PurePosixPath(path).name for path in written}
    return _Books(written, [f"legacy/{p}" for p in written], sorted(before - names), review)


def _generated(path: Path) -> bool:
    with path.open("rb") as file:
        return file.readline().startswith(b"# generated by harness")


def _keep_time(bundle: Path, previous: bytes) -> None:
    """Keep the time of the last run when nothing else is different."""
    content = bundle.read_bytes() if bundle.is_file() else b""
    old = _TIME.search(previous)
    if old and _TIME.sub(b"", content) == _TIME.sub(b"", previous):
        bundle.write_bytes(previous)


def _check(root: Path, folder: str, workbooks: list[str]) -> None:
    """Refuse a bundle that does not fit the schema or its definition file."""
    files = [path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()]
    part = Project.build(root, files, lambda path: read_text(root / path))
    bundle = part.artifacts[f"{folder}/{BUNDLE}"]
    checked = [bundle, *(part.artifacts[f"{folder}/legacy/{path}"] for path in workbooks)]
    problems = [
        f"{found.location}: {found.message}"
        for artifact in checked
        for found in check_artifact(part, artifact)
        if found.severity == "error"
    ]
    if not problems:
        item = bundle.data["object"]
        file = item["definition_file"]
        if file_digest(root / folder / file) != item["definition_sha256"]:
            problems.append(f"`definition_sha256` is not the hash of `{file}`.")
    if problems:
        raise CheckFailedError("The bundle is not valid:\n- " + "\n- ".join(problems))


def _with_bundle(path: Path, manifest: Artifact, workbooks: list[str] | None) -> bytes | None:
    """Return the manifest text with `legacy.bundle` and `legacy.workbooks`, or None when both
    are right. Comments and layout stay as they are."""
    legacy: dict[str, Any] = manifest.data["legacy"]
    wanted = {**legacy, "bundle": BUNDLE}
    if workbooks is not None and (workbooks or "workbooks" in legacy):
        wanted["workbooks"] = workbooks
    if wanted == legacy:
        return None
    text = path.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)
    document = manifest.document
    place = "bundle" if "bundle" in legacy else "dataset"
    number = document.line(("legacy", place)) if document else None
    match = re.match(rf"^(\s+){place}:", lines[number - 1]) if number else None
    hint = f"add `bundle: {BUNDLE}` below `legacy:` first"
    if not (document and number and match):
        raise CheckFailedError(f"{manifest.path}: {hint}.")
    indent = match[1]
    listed = f"{indent}workbooks: [{', '.join(wanted.get('workbooks', []))}]{newline}"
    edits: list[tuple[int, int, list[str]]] = []  # first line, lines replaced, new lines
    if "workbooks" in wanted and "workbooks" in legacy:
        first = document.line(("legacy", "workbooks"))
        if not first:
            raise CheckFailedError(f"{manifest.path}: set `legacy.workbooks` by hand.")
        end = first
        while end < len(lines) and _below(lines[end], indent):
            end += 1
        edits.append((first - 1, end - first + 1, [listed]))
    bundle_line = [f"{indent}bundle: {BUNDLE}{newline}"]
    if "workbooks" in wanted and "workbooks" not in legacy:
        bundle_line.append(listed)
    if place == "bundle":
        edits.append((number - 1, 1, bundle_line))
    else:
        edits.append((number, 0, bundle_line))
    for first, count, new in sorted(edits, reverse=True):
        lines[first : first + count] = new
    changed = "".join(lines)
    if parsed(changed) != {**manifest.data, "legacy": wanted}:
        raise CheckFailedError(
            f"{manifest.path}: {hint}, and write `legacy.workbooks` on one line."
        )
    return changed.encode("utf-8")


def _below(line: str, indent: str) -> bool:
    """Tell whether a line continues a key at `indent`: deeper, or a list item at its level."""
    if not line.strip():
        return False
    deeper = line.startswith(indent) and len(line) - len(line.lstrip()) > len(indent)
    return deeper or line.startswith(f"{indent}- ")
