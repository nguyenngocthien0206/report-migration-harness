"""Reads the source and landing of a job again and sums both up per partition (L0, SPEC 25.1).

`harness ingest run` does it right after a load, `harness recon run` at any later time. Later, the
source has moved on: rows whose cursor is above the highest one in landing come with the next load.
They are left out, and so are the rows of landing that they will replace.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.core.ingestion.l0 import (
    Check,
    Summary,
    compare,
    empty,
    key_of,
    merge,
    newest_per_key,
    split,
)
from harness.core.ingestion.models import Job
from harness.core.ingestion.observe import Landing
from harness.core.ingestion.sources import (
    api_rows,
    cursor_parameter,
    cursor_place,
    list_files,
    open_source,
    read_file,
    select_statement,
    since_text,
    table_rows,
)
from harness.core.ingestion.values import convert
from harness.core.project import Project, custom_property, find

type Row = Mapping[str, Any]
type PartitionKey = Callable[[Row], str | None]

FILE = "_source_file"
SOURCE_FILE = "source_file"  # the grain of a file source


@dataclass(frozen=True, slots=True)
class Partition:
    """How rows are grouped: by the value of a landing column, a time by its day."""

    name: str
    column: str

    def of(self, row: Row) -> str | None:
        """Return the partition of a row."""
        value = row[self.column]
        if isinstance(value, dt.datetime):
            value = value.date()
        if value is None:
            return None
        return value.isoformat() if isinstance(value, dt.date) else str(value)


@dataclass(slots=True)
class Sides:
    """Both sides by partition. `explained` has the source without the rows that never came."""

    job: Job
    partition: Partition | None
    source: dict[str | None, Summary]
    landing: dict[str | None, Summary]
    checks: list[Check]
    file_checksums: dict[str, tuple[str, list[str]]] = field(default_factory=dict)
    missing: dict[str | None, int] = field(default_factory=dict)
    explained: dict[str | None, Summary] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def partition_of(project: Project, job: Job, column: str | None = None) -> Partition | None:
    """Return how L0 groups the rows of a job.

    Files are compared one by one, unless a merge moves rows between them. Else it is the partition
    column of the landing contract, else the cursor. The physical design may keep months; a business
    date is still compared by day, so that a break names the day.
    """
    names = {item.name for item in job.columns}
    if column is not None:
        return Partition(column, FILE if column == SOURCE_FILE else column)
    if job.source.type == "file" and job.strategy != "merge":
        return Partition(SOURCE_FILE, FILE)
    spec = project.by_id("ingest").get(job.spec)
    name = ((spec.data if spec else {}).get("landing") or {}).get("contract")
    contract = project.by_id("contract").get(str(name))
    found = _partition_columns(contract.data if contract else {})
    chosen = next((item for item in found if item in names), job.cursor)
    return Partition(chosen, chosen) if chosen else None


def _partition_columns(contract: Mapping[str, Any]) -> list[str]:
    design = custom_property(contract, "harness.physical")
    listed = [str(name) for _, name in find(design, "partition_by.*.column")]
    flagged = [
        str(item.get("name"))
        for _, item in find(contract, "schema.*.properties.*")
        if isinstance(item, dict) and item.get("partitioned") is True
    ]
    return [*listed, *flagged]


def read_sides(
    job: Job,
    root: Path,
    secrets: Mapping[str, str],
    partition: Partition | None,
    highest: Any = None,
    *,
    later: bool = False,
) -> Sides:
    """Read both sides and compare them. No landing table counts as an empty one.

    `highest` is the highest cursor value that the source had before the load. `later` says that no
    load ran just now, so newer rows of the source are waiting and not missing.
    """
    with Landing(job, root) as landing:
        if job.source.type == "file":
            reader: _Reader = _Files(job, root, secrets, landing)
        else:
            reader = _Rows(job, root, secrets, landing, highest, later=later)
        part = partition.of if partition else None
        files = FILE if job.source.type == "file" else ""
        source = split(job, reader.source(), part, files)
        here = split(job, reader.landing(), part, files)
        checksums = reader.checksums
        checks = compare(job, merge(job, source), merge(job, here), checksums)
        found = Sides(job, partition, source, here, checks, checksums, warnings=reader.warnings)
        if later and reader.waiting:
            found.warnings.append(f"{reader.waiting} rows of the source wait for the next load.")
        differ = {name for name in {*source, *here} if not _same(job, source, here, name)}
        if job.source.type == "file":
            differ &= set(here)  # a file that landing does not know may simply wait for its load
        if differ and job.keys and job.mode == "incremental":
            _look_for_gaps(found, reader, differ, files)
    return found


def _same(
    job: Job,
    source: Mapping[str | None, Summary],
    landing: Mapping[str | None, Summary],
    name: str | None,
) -> bool:
    left, right = source.get(name) or empty(job), landing.get(name) or empty(job)
    return (left.count, left.totals, left.deleted, left.checksums) == (
        right.count,
        right.totals,
        right.deleted,
        right.checksums,
    )


def _look_for_gaps(sides: Sides, reader: _Reader, differ: set[str | None], files: str) -> None:
    """Read both sides once more, and sum up what landing should have without the lost rows.

    A row is lost when landing does not have its key anywhere, although its cursor is not above the
    highest one: an incremental load never comes back to it. A key that landing keeps in another
    partition is not lost.
    """
    job, part = sides.job, sides.partition
    keys = {key_of(job, row) for row in reader.landing()}

    def of(row: Row) -> str | None:
        return part.of(row) if part else None

    def present() -> Iterator[Row]:
        for row in reader.source():
            name = of(row)
            if name not in differ:
                continue
            if key_of(job, row) in keys:
                yield row
            else:
                sides.missing[name] = sides.missing.get(name, 0) + 1

    explained = split(job, present(), of, files)
    sides.explained = {name: explained.get(name) or empty(job) for name in sides.missing}


class _Reader:
    """Yields the rows of both sides, as often as asked."""

    def __init__(self, job: Job, root: Path, secrets: Mapping[str, str], landing: Landing) -> None:
        self.job, self.root, self.secrets, self.table = job, root, secrets, landing
        self.checksums: dict[str, tuple[str, list[str]]] = {}
        self.warnings: list[str] = []
        self.waiting = 0  # rows of the source that came after the last load

    def source(self) -> Iterable[Row]:
        """Yield the rows that landing must have."""
        raise NotImplementedError

    def landing(self) -> Iterable[Row]:
        """Yield the rows of landing that the source can still answer for."""
        raise NotImplementedError


class _Rows(_Reader):
    """A table or an API."""

    def __init__(
        self,
        job: Job,
        root: Path,
        secrets: Mapping[str, str],
        landing: Landing,
        highest: Any,
        *,
        later: bool,
    ) -> None:
        super().__init__(job, root, secrets, landing)
        self.late: set[tuple[Any, ...]] = set()
        self.last: Any = None
        if job.mode == "incremental" and job.cursor and (later or job.source.type == "database"):
            # Rows are left out here and not in the query: landing cuts a time to microseconds, so
            # the last row of a finer source would be above its own limit.
            tops = [v for v in (highest, _highest(landing, job)) if v is not None]
            self.last = max(tops, default=None)

    def source(self) -> Iterator[Row]:
        """Yield the rows up to the highest cursor. A row without one never loads, so it counts."""
        cursor, self.waiting = self.job.cursor, 0
        for row in self._read():
            value = row[cursor] if cursor and self.last is not None else None
            if value is None or value <= self.last:
                yield row
            else:
                self.waiting += 1
                if self.job.keys:
                    self.late.add(key_of(self.job, row))

    def landing(self) -> Iterator[Row]:
        """Yield the rows of landing, without those that a newer row will replace."""
        for row in self.table.rows():
            if not self.late or key_of(self.job, row) not in self.late:
                yield row

    def _read(self) -> Iterator[Row]:
        job = self.job
        if job.source.type == "api":
            since = since_text(job, job.initial) if job.mode == "incremental" else None
            yield from api_rows(job, self.secrets, since, strict=False)
            return
        conditions, params = [], {}
        if job.mode == "incremental" and job.initial is not None:
            conditions.append(f"({{cursor}} >= {cursor_place(job, 'first')} or {{cursor}} is null)")
            params["first"] = cursor_parameter(job, job.initial)
        source = open_source(job, self.root, self.secrets)
        try:
            yield from table_rows(job, source, select_statement(job, *conditions), params)
        finally:
            source.close()


def _highest(landing: Landing, job: Job) -> Any:
    """Return the highest cursor value of landing as its rows are typed."""
    if not job.cursor:
        return None
    column = {**job.column(job.cursor).model_dump(), "source": job.cursor}
    return convert(landing.highest(), {**column, "nullable": True, "zoned": None})


class _Files(_Reader):
    """The files of a folder. A file that left the folder cannot be compared any more."""

    def __init__(self, job: Job, root: Path, secrets: Mapping[str, str], landing: Landing) -> None:
        super().__init__(job, root, secrets, landing)
        key = job.files.key
        landed = landing.files()
        names = {checksum: name for name, checksum in sorted(landed, reverse=True)}
        rows: list[Row] = []
        seen = set()
        for file in list_files(job, root, secrets):
            if file.identity(key) in seen:
                continue  # a copy of a file that counts once
            seen.add(file.identity(key))
            # Without the name in the key, landing may know this file under an older name.
            label = file.name if "name" in key else names.get(file.checksum, file.name)
            found = [{**row, FILE: label} for row in read_file(job, file)[1]]
            rows += found
            if found:
                there = [c for name, c in landed if name == label]
                if "checksum" in key:
                    there = [c for c in there if c == file.checksum]
                self.checksums[label] = (file.checksum, there)
        self._warn(landed)
        if job.strategy == "merge":
            rows = newest_per_key(job, rows)
            kept = {str(row[FILE]) for row in rows}
            self.checksums = {name: pair for name, pair in self.checksums.items() if name in kept}
        self._rows = rows

    def _warn(self, landed: Iterable[tuple[str, str]]) -> None:
        key, landed = self.job.files.key, list(landed)
        if gone := {name for name, _ in landed} - set(self.checksums):
            self.warnings.append(f"{len(gone)} loaded files are not in the folder any more.")
        if "name" not in key or "checksum" not in key:
            return
        old = {
            pair
            for pair in landed
            if pair[0] in self.checksums and pair[1] != self.checksums[pair[0]][0]
        }
        if old:
            self.warnings.append(
                f"Landing keeps older versions of files ({len(old)}). L0 does not compare them."
            )

    def source(self) -> Iterable[Row]:
        """Yield the rows of every file in the folder."""
        return self._rows

    def landing(self) -> Iterator[Row]:
        """Yield the rows of the files that are in the folder."""
        by_checksum = "checksum" in self.job.files.key
        for row in self.table.rows([FILE, "_source_checksum"]):
            known = self.checksums.get(row[FILE])
            if known and (not by_checksum or row["_source_checksum"] == known[0]):
                yield row
