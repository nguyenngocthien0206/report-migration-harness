"""Loads the new files of a drop folder."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from harness.bindings.ingestion.builtin import SOURCE_CHECKSUM, SOURCE_FILE, BuiltinBinding
from harness.core.ingestion.models import Job
from harness.core.ingestion.sources import list_files, new_files, read_file
from harness.interfaces import ExecContext, WritableConnector


class FileCopy(BuiltinBinding):
    """The built-in binding for files."""

    name = "file_copy"
    source_type = "file"

    def read(
        self, job: Job, out: Path, ctx: ExecContext, target: WritableConnector
    ) -> tuple[list[str], Iterable[Mapping[str, Any]]]:
        """Read every file that landing does not have yet."""
        files = new_files(job, list_files(job, ctx.root, ctx.secrets), landed_files(job, target))
        loaded: list[str] = []  # filled while the rows are read; a file without rows is not loaded

        def rows() -> Iterator[Mapping[str, Any]]:
            for file in files:
                mark = {SOURCE_FILE: file.name, SOURCE_CHECKSUM: file.checksum}
                for number, row in enumerate(read_file(job, file)[1]):
                    if not number:
                        loaded.append(file.name)
                    yield {**row, **mark}

        return loaded, rows()


def landed_files(job: Job, target: WritableConnector) -> set[tuple[str, str]]:
    """Return name and checksum of every file in landing."""
    sql = f'select distinct "{SOURCE_FILE}", "{SOURCE_CHECKSUM}" from {job.target.relation}'  # noqa: S608
    return {(str(name), str(sum_)) for batch in target.stream(sql) for name, sum_ in batch}
