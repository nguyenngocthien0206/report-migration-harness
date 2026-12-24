"""L0 reconciliation: the source against landing (SPEC 25.1).

Both sides are read whole and summed up in the same way, per partition. `harness.core.recon` turns
the partitions into lines, breaks and reports.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.ingestion.models import Job


@dataclass(frozen=True, slots=True)
class Check:
    """One figure on both sides. `scope` is a column or a file."""

    check: str
    scope: str
    source: Any
    landing: Any

    @property
    def passed(self) -> bool:
        """Tell whether both sides agree."""
        return bool(self.source == self.landing)


@dataclass(slots=True)
class Summary:
    """Figures of one side. The order of the rows does not matter."""

    count: int = 0
    totals: dict[str, Decimal] = field(default_factory=dict)
    checksums: dict[str, int] = field(default_factory=dict)
    highest: Any = None
    deleted: int = 0
    files: dict[str, int] = field(default_factory=dict)


def summarize(job: Job, rows: Iterable[Mapping[str, Any]], file_column: str = "") -> Summary:
    """Sum up converted rows. `file_column` is the column that names the file of a row."""
    return merge(job, split(job, rows, None, file_column))


def split(
    job: Job,
    rows: Iterable[Mapping[str, Any]],
    partition: Callable[[Mapping[str, Any]], str | None] | None,
    file_column: str = "",
) -> dict[str | None, Summary]:
    """Sum up converted rows per partition. Without `partition` there is one, `None`."""
    found: dict[str | None, Summary] = {}
    for row in rows:
        part = partition(row) if partition else None
        if part not in found:
            found[part] = empty(job)
        _add(job, found[part], row, file_column)
    return found


def empty(job: Job) -> Summary:
    """Return the figures of no rows."""
    return Summary(
        totals={column.name: Decimal(0) for column in job.columns if _summed(column)},
        checksums={column.name: 0 for column in job.columns if not column.lost},
    )


def merge(job: Job, parts: Mapping[str | None, Summary]) -> Summary:
    """Return the figures of all partitions together."""
    whole = empty(job)
    for part in parts.values():
        whole.count += part.count
        whole.deleted += part.deleted
        for name, total in part.totals.items():
            whole.totals[name] += total
        for name, digest in part.checksums.items():
            whole.checksums[name] = (whole.checksums[name] + digest) % 2**64
        for name, count in part.files.items():
            whole.files[name] = whole.files.get(name, 0) + count
        if part.highest is not None:
            known = whole.highest
            whole.highest = part.highest if known is None else max(known, part.highest)
    return whole


def key_of(job: Job, row: Mapping[str, Any]) -> tuple[Any, ...]:
    """Return the primary key of a row, empty when the spec has none."""
    return tuple(row[name] for name in job.keys)


def _add(job: Job, summary: Summary, row: Mapping[str, Any], file_column: str) -> None:
    summary.count += 1
    for name in summary.totals:
        summary.totals[name] += row[name] or 0
    key = list(key_of(job, row))
    for name in summary.checksums:
        # The key is part of it, so values that moved to another row show.
        text = repr([*key, name, row[name]]).encode("utf-8", "surrogatepass")
        digest = int.from_bytes(hashlib.sha256(text).digest()[:8])
        summary.checksums[name] = (summary.checksums[name] + digest) % 2**64
    if job.cursor and row[job.cursor] is not None:
        value = row[job.cursor]
        summary.highest = value if summary.highest is None else max(summary.highest, value)
    if job.soft_delete and row[job.soft_delete]:
        summary.deleted += 1
    if file_column:
        name = str(row[file_column])
        summary.files[name] = summary.files.get(name, 0) + 1


def _summed(column: Any) -> bool:
    return bool(column.control_total and not column.lost and column.kind in ("number", "integer"))


def compare(
    job: Job,
    source: Summary,
    landing: Summary,
    checksums: Mapping[str, tuple[str, Sequence[str]]] | None = None,
) -> list[Check]:
    """Return every check. `checksums` has the checksum of each file here and in landing."""
    checks = [Check("row_count", "", source.count, landing.count)]
    checks += [
        Check("control_total", name, source.totals[name], landing.totals[name])
        for name in source.totals
    ]
    if job.cursor:
        checks.append(Check("max_cursor", job.cursor, source.highest, landing.highest))
    if job.soft_delete:
        checks.append(Check("deleted_rows", job.soft_delete, source.deleted, landing.deleted))
    checks += [
        Check("checksum", name, f"{source.checksums[name]:016x}", f"{landing.checksums[name]:016x}")
        for name in source.checksums
    ]
    if job.strategy != "merge":  # a merge moves a row to the last file that has its key
        for name in sorted({*source.files, *landing.files}):
            checks.append(
                Check("row_count", name, source.files.get(name, 0), landing.files.get(name, 0))
            )
    for name, (here, there) in sorted((checksums or {}).items()):
        checks.append(Check("file_checksum", name, here, ", ".join(there)))
    return checks


def newest_per_key(job: Job, rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Return the last row of every key: what a merge of files in order leaves."""
    return list({key_of(job, row): row for row in rows}.values())
