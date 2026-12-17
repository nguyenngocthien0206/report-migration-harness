"""A harness project on disk: its root, its artifacts and the names they define."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from harness.core.layout import is_exempt, is_managed, is_unchecked, kind_of
from harness.core.loading import (
    DataPath,
    Document,
    DocumentError,
    parse_json,
    parse_yaml,
    read_text,
)
from harness.errors import ConfigError

CONFIG = "harness.yaml"


def find_root(start: Path) -> Path:
    """Return the closest folder with `harness.yaml`, else the root of the Git repository."""
    folder = start.resolve()
    parents = [folder, *folder.parents]
    for marker in (CONFIG, ".git"):
        for parent in parents:
            if (parent / marker).exists():
                return parent
    raise ConfigError(f"No `{CONFIG}` and no Git repository found at or above {start}.")


@dataclass(frozen=True, slots=True)
class Artifact:
    """One file of the project. `error` says why it has no document."""

    path: str
    kind: str
    text: str = ""
    document: Document | None = None
    error: DocumentError | None = None

    @property
    def data(self) -> dict[str, Any]:
        """Return the content, or an empty mapping when there is none to speak of."""
        if self.document is not None and isinstance(self.document.data, dict):
            return self.document.data
        return {}

    @property
    def folder(self) -> str:
        """Return the folder of the file."""
        return self.path.rpartition("/")[0]


def find(data: Any, pattern: str) -> Iterator[tuple[DataPath, Any]]:
    """Yield path and value of a dotted pattern. `*` is any item, a final `@` any key."""

    def walk(value: Any, parts: list[str], path: DataPath) -> Iterator[tuple[DataPath, Any]]:
        if not parts:
            yield path, value
        elif parts[0] == "@":
            for key in value if isinstance(value, dict) else ():
                yield (*path, key), key
        elif parts[0] == "*":
            items: Any = ()
            if isinstance(value, dict):
                items = value.items()
            elif isinstance(value, list):
                items = enumerate(value)
            for key, item in items:
                yield from walk(item, parts[1:], (*path, key))
        elif isinstance(value, dict) and parts[0] in value:
            yield from walk(value[parts[0]], parts[1:], (*path, parts[0]))

    yield from walk(data, pattern.split("."), ())


def texts(data: Any, pattern: str) -> list[str]:
    """Return the text values of a pattern."""
    return [value for _, value in find(data, pattern) if isinstance(value, str)]


def files_of(data: Any, pattern: str, folder: str = "") -> list[str]:
    """Return the file names of a pattern as the project spells them, so `./a` is `a`."""
    return [os.path.normpath(Path(folder) / name) for name in texts(data, pattern)]


def custom_property(data: Any, key: str) -> Any:
    """Return the value of a custom property of one object, or None."""
    entries = data.get("customProperties") if isinstance(data, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        if isinstance(entry, dict) and entry.get("property") == key:
            return entry.get("value")
    return None


def _parse(path: str, kind: str, read: Callable[[str], str]) -> Artifact:
    text = ""
    try:
        text = read(path)
        if kind == "canonical_sql":
            return Artifact(path, kind, text)
        document = parse_json(text) if path.endswith(".json") else parse_yaml(text)
    except DocumentError as error:
        return Artifact(path, kind, text, error=error)
    return Artifact(path, kind, text, document)


@dataclass(frozen=True)
class Project:
    """The managed folders below the root. `files` also holds files that are no artifacts."""

    root: Path
    artifacts: dict[str, Artifact]
    unchecked: tuple[str, ...]
    unknown: tuple[str, ...]
    files: tuple[str, ...]

    @classmethod
    def load(cls, root: Path) -> Project:
        """Read the project on disk."""
        return cls.build(root, _files(root), lambda path: read_text(root / path))

    @classmethod
    def build(cls, root: Path, files: Iterable[str], read: Callable[[str], str]) -> Project:
        """Read all artifacts from any source. A broken file never stops the others."""
        artifacts: dict[str, Artifact] = {}
        unchecked: list[str] = []
        unknown: list[str] = []
        files = sorted(files)
        for path in filter(is_managed, files):
            kind = kind_of(path)
            if kind is not None:
                artifacts[path] = _parse(path, kind, read)
            elif is_unchecked(path):
                unchecked.append(path)
            elif not is_exempt(path):
                unknown.append(path)
        return cls(root, artifacts, tuple(unchecked), tuple(unknown), tuple(files))

    def of(self, *kinds: str) -> list[Artifact]:
        """Return the artifacts of some kinds, in path order."""
        return [artifact for artifact in self.artifacts.values() if artifact.kind in kinds]

    def ids(self, kind: str) -> set[str]:
        """Return the ids of one kind."""
        return set(self.by_id(kind))

    def by_id(self, kind: str) -> dict[str, Artifact]:
        """Return the artifacts of one kind by id."""
        return self._by_id.get(kind, {})

    def named(self, kind: str, name: str) -> list[Artifact]:
        """Return every artifact with an id. Lint reports a second one, but it must not hide."""
        return [artifact for artifact in self.of(kind) if artifact.data.get("id") == name]

    @cached_property
    def _by_id(self) -> dict[str, dict[str, Artifact]]:
        found: dict[str, dict[str, Artifact]] = {}
        for artifact in self.artifacts.values():
            name = artifact.data.get("id")
            if isinstance(name, str):
                found.setdefault(artifact.kind, {}).setdefault(name, artifact)
        return found

    @cached_property
    def ports(self) -> set[str]:
        """Return `<product>/<output port>` of every product."""
        return {
            f"{name}/{port}"
            for name, product in self.by_id("product").items()
            for port in texts(product.data, "outputPorts.*.name")
        }

    @cached_property
    def metrics(self) -> set[str]:
        """Return `<pack>/<metric>@<major>` of every metric."""
        found = set()
        for metric in self.of("metric"):
            name, version = metric.data.get("id"), metric.data.get("version")
            if isinstance(name, str) and isinstance(version, str):
                found.add(f"{metric.path.split('/')[1]}/{name}@{version.split('.')[0]}")
        return found

    @cached_property
    def recons(self) -> set[str]:
        """Return recon ids: the written ones, and those the harness generates (SPEC 25.1)."""
        generated = {f"rec.l0.{name.removeprefix('ing.')}" for name in self.ids("ingest")}
        for name in self.ids("transform"):
            if name.startswith("tr.staging."):
                generated.add(f"rec.l1.{name.removeprefix('tr.staging.')}")
        for name, contract in self.by_id("contract").items():
            columns = [item for _, item in find(contract.data, "schema.*.properties.*")]
            if name.startswith("mart.") and any(
                custom_property(column, "harness.metricRef") for column in columns
            ):
                generated.add(f"rec.l2.{name.removeprefix('mart.')}")
        return generated | self.ids("recon")

    def provided(self, what: str) -> set[str]:
        """Return `<pack>/<name>` for one list in the `provides` block of every pack."""
        return {
            f"{pack.path.split('/')[1]}/{name}"
            for pack in self.of("pack")
            for name in texts(pack.data, f"provides.{what}.*")
        }

    def folders(self, kind: str) -> set[str]:
        """Return the second path part of a kind: pack names, platform names."""
        return {artifact.path.split("/")[1] for artifact in self.of(kind)}

    def values(self, kind: str, pattern: str) -> set[str]:
        """Return the text values of a pattern over all artifacts of a kind."""
        return {value for artifact in self.of(kind) for value in texts(artifact.data, pattern)}

    def has_file(self, path: str) -> bool:
        """Tell whether a file exists inside the project."""
        target = Path(os.path.normpath(self.root / path))
        return target.is_relative_to(self.root) and target.is_file()


_HIDDEN = re.compile(r"(^|/)\.")
# A hidden file there counts like any other (SPEC 9), except the one that macOS adds to folders.
_LEGACY = re.compile(r"migrations/[^/.][^/]*/legacy/(?!(.*/)?\.DS_Store\Z)")


def _files(root: Path) -> list[str]:
    """Return the files of the managed folders, without hidden ones."""
    if not root.is_dir():
        raise ConfigError(f"Project folder {root} does not exist.")
    paths = []
    for folder, folders, files in os.walk(root):
        if Path(folder) == root:
            # Only managed top folders: never walk `.venv`, `build` or nested projects.
            folders[:] = [name for name in folders if is_managed(f"{name}/x.yaml")]
        folders.sort()
        for name in files:
            path = (Path(folder) / name).relative_to(root).as_posix()
            if not _HIDDEN.search(path) or _LEGACY.match(path):
                paths.append(path)
    return sorted(paths)
