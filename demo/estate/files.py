"""Files that the demo writes into `.local/`, and the record of which ones are its own."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from estate.ddl import as_text
from harness.errors import ConfigError

LOCAL = Path(".local")
RECORD = LOCAL / "demo.json"


@dataclass(slots=True)
class Record:
    """What `setup` made. `reset` removes this and nothing else."""

    files: list[str] = field(default_factory=list)
    scale: int = 1
    seed: int = 0
    mutations: int = 0
    drifted: bool = False
    api_port: int | None = None
    api_pid: int | None = None
    sql_server: bool = False
    sql_port: int = 0

    @classmethod
    def load(cls, root: Path) -> Record | None:
        """Read the record, or return None when nothing was set up."""
        path = root / RECORD
        if not path.exists():
            return None
        try:
            return cls(**json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, TypeError) as error:
            raise ConfigError(
                f"{RECORD.as_posix()} is damaged. Delete it and run `harness demo setup` again."
            ) from error

    def save(self, root: Path) -> None:
        """Write the record."""
        self.files = sorted(set(self.files))
        write_text(root / RECORD, json.dumps(asdict(self), indent=2) + "\n")

    def add(self, root: Path, *paths: Path) -> None:
        """Remember files as made by the demo, before they are written."""
        self.files += [path.relative_to(root).as_posix() for path in paths]
        self.save(root)


def project_name(root: Path) -> str:
    """Name the services of one project folder, so that two copies never mix."""
    return f"harness-demo-{hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:8]}"


def write_text(path: Path, text: str, private: bool = False) -> None:
    """Write a file in one step, so that a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    part.touch(mode=0o600 if private else 0o644)
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(path)


def csv_text(columns: Sequence[str], rows: Iterable[Iterable[Any]]) -> str:
    """Return rows as CSV with a header."""
    lines: list[str] = []

    class Sink:
        def write(self, line: str) -> None:
            lines.append(line)

    writer = csv.writer(Sink(), lineterminator="\n")
    writer.writerow(columns)
    writer.writerows([as_text(value) for value in row] for row in rows)
    return "".join(lines)


def remove(root: Path, record: Record) -> list[str]:
    """Remove the recorded files and the folders that are empty after it."""
    local = (root / LOCAL).resolve()
    removed = []
    for name in [*record.files, RECORD.as_posix()]:
        path = root / name
        # The record is a plain file that anybody can edit, so never leave `.local/`.
        if not Path(os.path.normpath(path.resolve())).is_relative_to(local):
            continue
        if path.is_file():
            path.unlink()
            removed.append(name)
        folder = path.parent
        while folder.resolve() != local and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    return removed
