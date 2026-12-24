"""One append-only file per environment: `.harness/breaks/<env>.jsonl` (SPEC 25.4)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from harness.core.artifacts.breaks import Break
from harness.errors import CheckFailedError

FOLDER = ".harness/breaks"


class FileBreakStore:
    """Breaks in the project folder. The folder is not in Git."""

    name = "file"
    layer = "break_store"
    version = "1.0.0"

    def __init__(self, root: Path) -> None:
        """Remember the project."""
        self._folder = root / FOLDER

    def environments(self) -> Sequence[str]:
        """Return the environments that have a file, sorted."""
        return sorted(path.stem for path in self._folder.glob("*.jsonl"))

    def read(self, env: str) -> Sequence[Mapping[str, Any]]:
        """Return every record, oldest first. A broken line stops: nobody may lose a break."""
        path = self._folder / f"{env}.jsonl"
        if not path.is_file():
            return []
        found = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                Break.model_validate(record)
            except ValueError as error:  # also a record that is not valid
                raise CheckFailedError(
                    f"{FOLDER}/{path.name}:{number}: this line is no break record. Restore the "
                    "file: it is append-only and only `harness` writes it."
                ) from error
            found.append(record)
        return found

    def append(self, env: str, records: Sequence[Mapping[str, Any]]) -> None:
        """Add records at the end, in one write."""
        if not records:
            return
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{env}.jsonl"
        text = "".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records
        )
        with path.open("a", encoding="utf-8") as stream:
            stream.write(text)
