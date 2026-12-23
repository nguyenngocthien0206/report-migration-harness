"""Compares two builds of a mart: rows by the grain, totals, and totals per group (SPEC 33.2)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from harness.core.transform.models import TransformJob
from harness.core.verify.sandbox import quote, relation

MEASURES = ("integer", "number")
GROUPS = 100_000


@dataclass(frozen=True, slots=True)
class Measure:
    """A total before and after, as exact text. `None`: there was no mart before."""

    column: str
    before: str | None
    after: str | None


@dataclass(frozen=True, slots=True)
class Group:
    """One value of a text column of the grain whose rows or totals differ."""

    column: str
    value: str | None
    rows_before: int
    rows_after: int
    measures: tuple[Measure, ...] = ()


@dataclass(slots=True)
class MartImpact:
    """What a change of reference data does to one mart."""

    transform: str
    contract: str
    rows_after: int
    rows_before: int | None = None
    rows_added: int = 0
    rows_removed: int = 0
    rows_changed: int = 0
    measures: list[Measure] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)

    @property
    def moved(self) -> bool:
        """Tell whether any row is new, gone or different."""
        return bool(self.rows_added or self.rows_removed or self.rows_changed)


def compare(database: Any, before: TransformJob | None, after: TransformJob) -> MartImpact:
    """Compare a mart with the one built from the old data. Without one, every row is new."""
    names = [c.name for c in after.columns if c.kind in MEASURES and c.name not in after.grain]
    new = relation(after.schema_name, after.name)
    count, *sums = _totals(database, new, names)
    result = MartImpact(after.id, str(after.contract), rows_after=int(count or 0))
    if before is None:
        result.rows_added = result.rows_after
        result.measures = [
            Measure(name, None, total) for name, total in zip(names, sums, strict=True)
        ]
        return result
    old = relation(before.schema_name, before.name)
    had = {column.name for column in before.columns}
    both = [name for name in names if name in had]
    was, *old_sums = _totals(database, old, both)
    totals = dict(zip(both, old_sums, strict=True))
    result.rows_before = int(was or 0)
    result.measures = [
        Measure(name, totals.get(name), total) for name, total in zip(names, sums, strict=True)
    ]
    shared = [c.name for c in after.columns if c.name in had and c.name not in after.grain]
    result.rows_added, result.rows_removed, result.rows_changed = _rows(
        database, old, new, after.grain, shared
    )
    kinds = {column.name: column.kind for column in after.columns}
    for column in after.grain:
        if kinds[column] == "string":
            result.groups += _groups(database, old, new, column, both)
    return result


def _totals(database: Any, table: str, names: Sequence[str]) -> list[str | None]:
    sums = "".join(f", {_sum(name)}" for name in names)
    sql = f"select cast(count(*) as varchar){sums} from {table}"  # noqa: S608
    return [None if v is None else str(v) for v in database.query(sql, max_rows=1).rows[0]]


def _sum(name: str) -> str:
    return f"cast(coalesce(sum({quote(name)}), 0) as varchar)"


def _rows(
    database: Any, old: str, new: str, grain: Sequence[str], columns: Sequence[str]
) -> tuple[int, int, int]:
    """Count rows that are new, gone and different, matched by the grain."""
    same = " and ".join(f"b.{quote(k)} is not distinct from a.{quote(k)}" for k in grain)
    differs = " or ".join(f"b.{quote(c)} is distinct from a.{quote(c)}" for c in columns)
    found = database.query(
        "select (select count(*) from {new} as a where not exists "  # noqa: S608
        "(select 1 from {old} as b where {same})), "
        "(select count(*) from {old} as b where not exists "
        "(select 1 from {new} as a where {same})), "
        "(select count(*) from {new} as a join {old} as b on {same} where {differs})".format(
            new=new, old=old, same=same, differs=differs or "false"
        ),
        max_rows=1,
    ).rows[0]
    return int(found[0]), int(found[1]), int(found[2])


def _groups(database: Any, old: str, new: str, column: str, names: Sequence[str]) -> list[Group]:
    """Rows and totals per value of a column, before and after, where any of them differs."""
    sums = "".join(f", {_sum(name)}" for name in names)
    found: list[dict[str | None, list[str]]] = []
    for table in (old, new):
        sql = (
            f"select {quote(column)}, cast(count(*) as varchar){sums} "  # noqa: S608
            f"from {table} group by 1"
        )
        rows = database.query(sql, max_rows=GROUPS).rows
        found.append({row[0]: [str(value) for value in row[1:]] for row in rows})
    before, after = found
    nothing = ["0"] * (1 + len(names))
    groups = []
    for value in sorted(before.keys() | after.keys(), key=lambda v: (v is None, v or "")):
        was, now = before.get(value, nothing), after.get(value, nothing)
        if was != now:
            measures = tuple(Measure(*item) for item in zip(names, was[1:], now[1:], strict=True))
            groups.append(Group(column, value, int(was[0]), int(now[0]), measures))
    return groups
