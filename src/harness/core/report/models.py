"""A compiled report and the numbers it shows. Bindings get these models."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from harness.core.artifacts.reporting import Block, ChartBlock, Formatting, KpiBlock, PivotBlock
from harness.core.sql.shape import Shape

LANGUAGES = ("vi", "en")


@dataclass(frozen=True, slots=True)
class Column:
    """A column of a dataset. `kind` is its logical type when a contract names it."""

    name: str
    kind: str | None = None


@dataclass(frozen=True, slots=True)
class Source:
    """An output port that a dataset reads: its alias in SQL, and its relation on the platform.

    `columns` are the columns of the port that the report uses, and no other one. `copy_name` names
    the copy that a tool makes of the relation: that of the port, unless two products have such one.
    """

    alias: str
    port: str
    contract: str
    schema_name: str
    name: str
    columns: tuple[str, ...]
    copy_name: str

    @property
    def relation(self) -> str:
        """Return `schema.name`."""
        return f"{self.schema_name}.{self.name}"


@dataclass(frozen=True, slots=True)
class DatasetJob:
    """A dataset. `query` is canonical, with aliases and `:parameters`; `sql` runs as it is.

    `template` is for a tool that filters on its own copy of the port, such as a browser: SQL of the
    reference engine over the relation `ports.<copy_name>`, where the text `'__param_<name>__'`
    stands for the value of a parameter.

    `shape` is for a tool that writes its own queries; its condition is SQL of the platform with the
    same marks, over the columns of `${TABLE}`. It is None when the query is not that simple.
    """

    name: str
    source: Source
    query: str
    sql: str
    template: str
    columns: tuple[Column, ...]
    timezone: str | None = None
    shape: Shape | None = None


@dataclass(frozen=True, slots=True)
class ParameterJob:
    """A value the reader chooses, with the one of this run."""

    name: str
    type: str
    value: Any
    default: Any
    description: str | None = None
    options: tuple[str, str] | None = None  # the dataset and the column of the allowed values


@dataclass(frozen=True, slots=True)
class BlockJob:
    """A block with its name in the report, and the SQL of its rows when it filters a dataset."""

    page: str
    name: str
    spec: Block
    query: str | None = None
    sql: str | None = None
    template: str | None = None

    @property
    def path(self) -> str:
        """Return `<page>/<block>`."""
        return f"{self.page}/{self.name}"


@dataclass(frozen=True, slots=True)
class PageJob:
    """One page."""

    name: str
    titles: Mapping[str, str]
    blocks: tuple[BlockJob, ...]


@dataclass(frozen=True, slots=True)
class ReportJob:
    """Everything a binding needs to write a report, without its data."""

    id: str
    titles: Mapping[str, str]
    owner: str
    audience: tuple[str, ...]
    env: str
    platform: str
    database: str
    parameters: tuple[ParameterJob, ...]
    datasets: tuple[DatasetJob, ...]
    pages: tuple[PageJob, ...]
    formatting: Formatting
    binding_hints: Mapping[str, Any] = field(default_factory=dict)
    hidden: frozenset[str] = frozenset()  # names whose values no message and no evidence may show

    @property
    def slug(self) -> str:
        """Return the name of the report without `rpt.` and its domain."""
        return self.id.rpartition(".")[2]

    @property
    def blocks(self) -> tuple[BlockJob, ...]:
        """Return the blocks of every page, in order."""
        return tuple(block for page in self.pages for block in page.blocks)

    def dataset(self, name: str) -> DatasetJob:
        """Return a dataset by name."""
        return next(item for item in self.datasets if item.name == name)

    def block(self, path: str) -> BlockJob | None:
        """Return a block by `<page>/<block>`."""
        return next((item for item in self.blocks if item.path == path), None)

    def label(self, column: str, language: str) -> str:
        """Return what the reader sees for a column."""
        found = self.formatting.labels.get(column)
        text = column if found is None else str(getattr(found, language))
        return self._with_unit(text, column)

    def kpi_label(self, spec: KpiBlock, language: str) -> str:
        """Return what the reader sees above a KPI, which has a label of its own."""
        return self._with_unit(str(getattr(spec, f"label_{language}")), spec.value)

    def _with_unit(self, text: str, column: str) -> str:
        unit = self.formatting.units.get(column)
        return f"{text} ({unit})" if unit else text


type Value = str | int | Decimal | bool | dt.date | dt.datetime | None
# Where a number stands: its row, series or column values by field name, as text, sorted by field.
# A total leaves out the fields it adds up over.
type Place = tuple[tuple[str, str], ...]
type Cells = dict[tuple[Place, str], Value]


@dataclass(frozen=True, slots=True)
class Rows:
    """Rows of a dataset or a block, in the order they are shown."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Value, ...], ...]

    def column(self, name: str) -> list[Value]:
        """Return the values of one column."""
        at = self.columns.index(name)
        return [row[at] for row in self.rows]

    def records(self) -> list[dict[str, Value]]:
        """Return the rows by column name."""
        return [dict(zip(self.columns, row, strict=True)) for row in self.rows]


@dataclass(frozen=True, slots=True)
class View:
    """What a block shows, laid out for a binding.

    `down` are the keys of the rows and `across` those of the columns (a pivot; the series of a
    chart), in the order they are shown. `cells` holds every shown value; one that is missing there
    has no row behind it.
    """

    block: str
    type: str
    fields: tuple[str, ...] = ()
    row_fields: tuple[str, ...] = ()
    column_fields: tuple[str, ...] = ()
    down: tuple[tuple[Value, ...], ...] = ()
    across: tuple[tuple[Value, ...], ...] = ()
    cells: Cells = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Results:
    """The numbers of a report for one set of parameter values."""

    datasets: Mapping[str, Rows]
    views: Mapping[str, View]


__all__ = [
    "LANGUAGES",
    "BlockJob",
    "Cells",
    "ChartBlock",
    "Column",
    "DatasetJob",
    "KpiBlock",
    "PageJob",
    "ParameterJob",
    "PivotBlock",
    "Place",
    "ReportJob",
    "Results",
    "Rows",
    "Source",
    "Value",
    "View",
]
