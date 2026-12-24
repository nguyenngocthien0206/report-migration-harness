"""The job: one transform spec with its contracts and relations, ready for any binding.

Every binding gets the same job and decides nothing on its own: relations, column types, parameters
and the business timezone are all settled here. That is what makes two bindings comparable.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from harness.core.artifacts.base import Model
from harness.core.ingestion.types import ColumnKind


class OutputColumn(Model):
    """One column of the output contract, with its physical type on the platform."""

    name: str
    kind: ColumnKind
    type: str
    nullable: bool = True


class Input(Model):
    """What an input alias reads.

    `transform` names the transform that builds the relation; a landing table has none.
    `schema_name` and `name` make up `relation`.
    """

    alias: str
    relation: str
    schema_name: str
    name: str
    transform: str | None = None
    model: str | None = None


class Lookback(Model):
    """How far back an incremental run reads again."""

    value: int
    unit: Literal["minute", "hour", "day", "week", "month"]


class Window(Model):
    """How an incremental run changes the relation (see `docs/en/transforms.md`).

    `merge`: rows of the window replace the rows with the same `unique_key`. `append`: rows after
    the highest cursor are added. `insert_overwrite`: every row whose `unique_key` values are among
    the rows of the window is replaced.
    """

    strategy: Literal["merge", "append", "insert_overwrite"]
    unique_key: tuple[str, ...] = ()
    cursor: str
    lookback: Lookback | None = None


class Upsert(Model):
    """How a run changes a relation that keeps one row per key (scd0, scd1, accumulating fact).

    New keys are always added, and keys that left the source stay. `update` says whether a row that
    is there takes the new values. A null in a `keep` column never erases the value that is there.
    """

    key: tuple[str, ...]
    update: bool
    keep: tuple[str, ...] = ()


class History(Model):
    """How a run changes a relation that keeps every version of a key (scd2, snapshot).

    A key gets a new version when it is new, when its last version was closed, or when it changed:
    a `compare` column differs, nulls being equal (`check`), or `updated_at` is later (`timestamp`).
    The open version is closed at the start of the new one. A version starts at the run time, or at
    its `updated_at` with `timestamp`. With `close_missing`, the open version of a key that left
    the source is closed at the run time.
    """

    key: tuple[str, ...]
    strategy: Literal["check", "timestamp"]
    compare: tuple[str, ...] = ()
    updated_at: str | None = None
    valid_from: str
    valid_to: str
    is_current: str | None = None
    close_missing: bool = False

    @property
    def managed(self) -> tuple[str, ...]:
        """Columns that the pattern writes, so the SQL does not."""
        names = (self.valid_from, self.valid_to, self.is_current)
        return tuple(name for name in names if name is not None)


class CalendarRange(Model):
    """The days a calendar holds, both ends included."""

    start: str
    end: str


class TransformJob(Model):
    """One transform, compiled for one binding, platform and environment.

    `sql` reads the relations of the inputs. `query` is the same SELECT with the aliases kept, for a
    binding that names its inputs in its own way. Both are canonical SQL rendered for the platform.

    A reference table has `rows` instead of SQL: checked texts in the order of `columns`, `None` for
    a null (`harness.core.refdata`).
    """

    id: str
    layer: Literal["staging", "intermediate", "mart", "reference"]
    pattern: str
    description: str
    env: str
    binding: str
    platform: str
    database: str
    schema_name: str
    name: str
    contract: str | None = None
    materialization: Literal["view", "table", "incremental"]
    columns: tuple[OutputColumn, ...]
    grain: tuple[str, ...]
    keys: tuple[str, ...] = ()
    snapshot_period: Literal["day", "week", "month", "quarter", "year"] | None = None
    inputs: tuple[Input, ...] = ()
    sql: str
    query: str
    rows: tuple[tuple[str | None, ...], ...] | None = None
    incremental: Window | None = None
    upsert: Upsert | None = None
    history: History | None = None
    weight: str | None = None
    calendar: CalendarRange | None = None
    week_start: Literal["monday", "sunday"] = "monday"
    physical: dict[str, Any] | None = None
    owner: str = ""
    binding_hints: dict[str, Any] = Field(default_factory=dict)

    @property
    def relation(self) -> str:
        """`schema.name` of the output."""
        return f"{self.schema_name}.{self.name}"

    @property
    def selected(self) -> tuple[OutputColumn, ...]:
        """Columns that the SQL gives: all but those a history pattern writes itself."""
        managed = self.history.managed if self.history is not None else ()
        return tuple(column for column in self.columns if column.name not in managed)

    @property
    def state_key(self) -> tuple[str, ...]:
        """The key of a relation that keeps its rows between runs, else nothing."""
        state = self.upsert or self.history
        return state.key if state is not None else ()

    @property
    def required(self) -> tuple[str, ...]:
        """Columns that hold no null."""
        return tuple(column.name for column in self.columns if not column.nullable)
