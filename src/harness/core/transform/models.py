"""The job: one transform spec with its contracts and relations, ready for any binding.

Every binding gets the same job and decides nothing on its own: relations, column types, parameters
and the business timezone are all settled here. That is what makes two bindings comparable.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from harness.core.artifacts.base import Model
from harness.core.ingestion.types import ColumnKind

# Patterns built by this phase of `transforms`. The others of SPEC 32 come with `modeling-patterns`.
BUILT_PATTERNS = ("select", "fact_transaction", "fact_periodic_snapshot")
LATER = "modeling-patterns"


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


class TransformJob(Model):
    """One transform, compiled for one binding, platform and environment.

    `sql` reads the relations of the inputs. `query` is the same SELECT with the aliases kept, for a
    binding that names its inputs in its own way. Both are canonical SQL rendered for the platform.
    """

    id: str
    layer: Literal["staging", "intermediate", "mart"]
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
    incremental: Window | None = None
    physical: dict[str, Any] | None = None
    owner: str = ""
    binding_hints: dict[str, Any] = Field(default_factory=dict)

    @property
    def relation(self) -> str:
        """`schema.name` of the output."""
        return f"{self.schema_name}.{self.name}"

    @property
    def required(self) -> tuple[str, ...]:
        """Columns that hold no null."""
        return tuple(column.name for column in self.columns if not column.nullable)
