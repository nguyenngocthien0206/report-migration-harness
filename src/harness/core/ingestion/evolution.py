"""What happens when the source structure changed (SPEC 5.5, `schema_evolution`).

This runs before any binding, so every binding loads the same columns.

| | added column | changed type | lost column |
| --- | --- | --- | --- |
| allow | loaded, nullable | goes on if landing can hold it | new rows are null |
| ignore | not loaded, warning | cast to the old type, warning | null, warning |
| fail | stop | stop | stop |

JSON leaves out what is empty. So a field that no record has is null, and not a lost column.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from harness.core.artifacts.ingestion import SchemaChange
from harness.core.artifacts.platform import Typemap
from harness.core.ingestion.models import Column, Job
from harness.core.ingestion.types import SourceType, difference, holds, parse_type, physical_type
from harness.core.naming import snake
from harness.errors import CheckFailedError
from harness.interfaces import ColumnInfo


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between the contract and the source."""

    change: str
    column: str
    policy: SchemaChange
    detail: str


@dataclass(frozen=True, slots=True)
class Evolved:
    """The job for the source of today."""

    job: Job
    changes: tuple[Change, ...]
    warnings: tuple[str, ...] = ()


def evolve(
    job: Job,
    observed: Sequence[ColumnInfo],
    landed: Sequence[ColumnInfo],
    typemap: Typemap,
    left_out: Sequence[str] = (),
) -> Evolved:
    """Apply the policies. `landed` are the columns that landing has, `left_out` those of the spec.

    Raises CheckFailedError for the first change that must stop the run.
    """
    found = {item.name: item for item in observed}
    changes: list[Change] = []
    warnings: list[str] = []
    columns: list[Column] = []
    for column in job.columns:
        item = found.pop(column.source, None)
        if item is None and is_json(job) and column.nullable:
            warnings.append(f"No new record has `{column.source}`. It is null in all of them.")
            columns.append(column)
            continue
        if item is None:
            changes.append(_lost(job, column))
            # Files are compared as a whole, and older ones still have the column.
            lost = job.source.type == "database"
            columns.append(column.model_copy(update={"lost": lost, "compared": not lost}))
            continue
        change = _retyped(job, column, item)
        if change is not None:
            changes.append(change)
        columns.append(column)
    ignored = [name for name in found if name in left_out]
    for name, item in found.items():
        if name in left_out:
            continue
        policy = job.evolution.add_columns
        kind = item.physical_type or "text"
        changes.append(Change("add_columns", name, policy, f"`{name}` ({kind}) is new."))
        if policy == "fail":
            raise _stop(job, changes[-1])
        if policy == "ignore":
            ignored.append(name)
            continue
        columns.append(_added(job, item, columns, landed, typemap))
    if job.strategy == "append" and landed:
        # Rows that landing has already would come again, because they have a value there now.
        here = {item.name for item in landed}
        columns = [
            column if column.name in here else column.model_copy(update={"compared": False})
            for column in columns
        ]
    update = {"columns": columns, "ignored": tuple(sorted(ignored))}
    return Evolved(job.model_copy(update=update), tuple(changes), tuple(warnings))


def is_json(job: Job) -> bool:
    """Tell whether the source gives JSON records, which leave out what is empty."""
    return job.source.type == "api" or (
        job.source.type == "file" and job.files.format in ("json", "jsonl")
    )


def _stop(job: Job, change: Change) -> CheckFailedError:
    return CheckFailedError(
        f"{job.spec}: {change.detail} `schema_evolution.{change.change}` is `{change.policy}`. "
        "Nothing was loaded. Update the contracts, or change the policy."
    )


def _lost(job: Job, column: Column) -> Change:
    policy = job.evolution.drop_columns
    change = Change("drop_columns", column.source, policy, f"`{column.source}` is gone.")
    if policy == "fail":
        raise _stop(job, change)
    if not column.nullable or column.name in (*job.keys, job.cursor, job.soft_delete):
        raise CheckFailedError(
            f"{job.spec}: `{column.source}` is gone, but landing needs it. Nothing was loaded."
        )
    return change


def _retyped(job: Job, column: Column, item: ColumnInfo) -> Change | None:
    """Compare types where the source declares them. In CSV and JSON the values decide."""
    typed = job.source.type == "database" or (
        job.source.type == "file" and job.files.format == "parquet"
    )
    old, new = parse_type(column.declared or ""), parse_type(item.physical_type)
    if old is None or not typed:
        return None
    if new is not None and not difference(old, new):
        return None
    policy = job.evolution.type_change
    detail = f"`{column.source}` was {column.declared} and is now {item.physical_type}."
    change = Change("type_change", column.source, policy, detail)
    if policy == "fail":
        raise _stop(job, change)
    if new is not None and None not in (old.zoned, new.zoned) and old.zoned != new.zoned:
        # The same clock time would mean another moment (D-047).
        raise CheckFailedError(
            f"{job.spec}: {detail} One has an offset and the other has none, so old and new rows "
            "would not mean the same. Nothing was loaded. Update the contracts and load it again."
        )
    if policy == "allow" and not (new and holds(column.kind, column.precision, column.scale, new)):
        raise CheckFailedError(
            f"{job.spec}: {detail} Landing has {column.type}, which cannot hold it. "
            "Nothing was loaded."
        )
    return change


def _added(
    job: Job,
    item: ColumnInfo,
    columns: Sequence[Column],
    landed: Sequence[ColumnInfo],
    typemap: Typemap,
) -> Column:
    name = snake(item.name)
    if name in {column.name for column in columns}:
        raise CheckFailedError(f"{job.spec}: `{item.name}` would be a second column `{name}`.")
    found = parse_type(item.physical_type or "text")
    if found is None:
        raise CheckFailedError(
            f"{job.spec}: `{item.name}` is new and of type {item.physical_type}, which the harness "
            "does not load. Exclude it in `load.columns.exclude`."
        )
    # An earlier run may have added it already. Then its type there stays.
    before = next((parse_type(c.physical_type) for c in landed if c.name == name), None)
    kind: SourceType = before or found
    text, precision, scale = physical_type(typemap, kind.kind, kind.precision, kind.scale)
    return Column(
        source=item.name,
        name=name,
        kind=kind.kind,
        type=text,
        precision=precision,
        scale=scale,
        declared=item.physical_type or None,
        zoned=bool(found.zoned),
    )
