"""What the source and landing look like right now, before a binding runs."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from decimal import Decimal
from itertools import chain
from pathlib import Path
from typing import Any

from harness.core.connect import open_database
from harness.core.ingestion.evolution import is_json
from harness.core.ingestion.models import Job
from harness.core.ingestion.readers import FileProblem, read_records
from harness.core.ingestion.sources import (
    SourceFile,
    describe_table,
    list_files,
    new_files,
    open_api,
    open_source,
    read_file,
    since_text,
)
from harness.core.ingestion.values import convert_record
from harness.errors import CheckFailedError
from harness.interfaces import ColumnInfo, Connector

type Row = dict[str, Any]


class Landing:
    """Reads the landing table of a job on the reference engine."""

    def __init__(self, job: Job, root: Path) -> None:
        """Remember where it is. The file may not exist yet."""
        self._job = job
        self._path = root / job.target.database
        self._connector: Connector | None = None

    def __enter__(self) -> Landing:
        """Open the file when there is one."""
        if self._path.is_file():
            self._connector = open_database(
                self._job.target.platform, f"duckdb:///{self._path}", "duckdb"
            )
        return self

    def __exit__(self, *_: object) -> None:
        """Release the file, so that a binding can write it."""
        if self._connector is not None:
            self._connector.close()

    def columns(self) -> list[ColumnInfo]:
        """Return its columns, or none when it does not exist."""
        if self._connector is None:
            return []
        return list(self._connector.describe(self._job.target.schema_name, self._job.target.table))

    def values(self, sql: str) -> list[tuple[Any, ...]]:
        """Return the rows of a query. `{table}` stands for the landing table."""
        if self._connector is None or not self.columns():
            return []
        text = sql.format(table=self._job.target.relation)
        return [row for batch in self._connector.stream(text) for row in batch]

    def highest(self) -> Any:
        """Return the highest cursor value, or None."""
        found = self.values(f'select max("{self._job.cursor}") from {{table}}')  # noqa: S608
        return found[0][0] if found and self._job.cursor else None

    def files(self) -> list[tuple[str, str]]:
        """Return name and checksum of every file that was loaded."""
        return [
            (str(name), str(checksum))
            for name, checksum in self.values(
                'select distinct "_source_file", "_source_checksum" from {table}'
            )
        ]

    def rows(self, extra: Sequence[str] = ()) -> Iterator[Row]:
        """Yield all rows as the job types them. A column that landing lacks is null."""
        here = {item.name for item in self.columns()}
        if self._connector is None or not here:
            return
        # An old null can be there, and times are in UTC without saying so.
        landed: Row = {"nullable": True, "zoned": None}
        columns = [c.model_dump() | landed | {"source": c.name} for c in self._job.columns]
        names = [*(column["name"] for column in columns), *extra]
        listed = ", ".join(f'{"" if name in here else "null as "}"{name}"' for name in names)
        for batch in self._connector.stream(
            f"select {listed} from {self._job.target.relation}"  # noqa: S608 - names are quoted
        ):
            for values in batch:
                record = dict(zip(names, values, strict=True))
                yield {**record, **convert_record(record, columns)}


def observe(
    job: Job, root: Path, secrets: Mapping[str, str], landing: Landing
) -> list[ColumnInfo] | None:
    """Return the columns of the source, or None when it has nothing new to look at."""
    if job.source.type == "database":
        connector = open_source(job, root, secrets)
        try:
            return describe_table(job, connector)
        finally:
            connector.close()
    if job.source.type == "api":
        start = landing.highest() if job.mode == "incremental" else None
        since = since_text(job, job.initial if start is None else start)
        # Every page, because a field can be missing on the first one.
        pages = open_api(job, secrets).pages(since if job.mode == "incremental" else None)
        return infer(chain.from_iterable(pages)) or None
    landed = landing.files()
    files = new_files(job, list_files(job, root, secrets), landed)
    return _file_columns(job, files, {name for name, _ in landed}) if files else None


def _file_columns(
    job: Job, files: Sequence[SourceFile], landed: set[str]
) -> list[ColumnInfo] | None:
    """Return the fields of all new files. A column that one of them lacks counts as gone."""
    found: dict[str, ColumnInfo] = {}
    complete: set[str] | None = None
    for file in files:
        fields, rows = read_file(job, file)
        if next(rows, None) is None:
            if file.name in landed and "name" in job.files.key:
                raise CheckFailedError(
                    f"{job.spec}: {file.name} is empty now, but landing has rows of it. "
                    "Nothing was loaded."
                )
            continue
        if is_json(job):
            fields = infer(_json_records(job, file))
        for item in fields:
            found.setdefault(item.name, item)
        names = {item.name for item in fields}
        if complete is None or is_json(job):  # JSON leaves out what is empty
            complete = names | (complete or set())
        else:
            complete &= names
    if complete is None:
        return None
    declared = {column.source for column in job.columns}
    return [item for name, item in found.items() if name in complete or name not in declared]


def _json_records(job: Job, file: SourceFile) -> list[Mapping[str, Any]]:
    try:
        records = read_records(file.content, job.files.format, encoding=job.files.encoding)[1]
        return [record for _, record in records]
    except FileProblem:
        return []  # reading the rows has reported it


def infer(records: Iterable[Mapping[str, Any]]) -> list[ColumnInfo]:
    """Return the fields of JSON records with the type that all their values have."""
    kinds: dict[str, set[type]] = {}
    filled: Counter[str] = Counter()
    count = 0
    for count, record in enumerate(records, 1):  # noqa: B007 - used after the loop
        for name, value in record.items():
            found = kinds.setdefault(name, set())
            if value is not None:
                found.add(type(value))
                filled[name] += 1
    return [
        ColumnInfo(name, _common_type(found), filled[name] < count) for name, found in kinds.items()
    ]


def _common_type(kinds: set[type]) -> str:
    if kinds == {bool}:
        return "boolean"
    if kinds == {int}:
        return "bigint"
    if kinds and kinds <= {int, float, Decimal}:
        return "number"
    return "text" if kinds else ""
