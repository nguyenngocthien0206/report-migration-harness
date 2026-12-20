"""What the harness knows about a legacy object after it read the definition."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, NamedTuple

from sqlglot import exp

from harness.core.sql.tsql.functions import Value
from harness.core.sql.tsql.parser import Legacy

NO_NAME = "(no column name)"  # as SQL Server Management Studio shows it
type ModuleType = Literal["view", "procedure", "function"]
type ScriptType = ModuleType | Literal["table"]


class Name(NamedTuple):
    """A name of up to four parts. Missing parts are empty."""

    server: str
    database: str
    schema: str
    name: str

    @classmethod
    def of(cls, parts: list[str]) -> Name:
        """Read the parts from the right."""
        return cls(*[*[""] * (4 - len(parts)), *parts][-4:])

    @property
    def full(self) -> str:
        """Return the parts that are there, joined by dots."""
        return ".".join(part for part in self if part)

    @property
    def is_local(self) -> bool:
        """Tell whether this is a temp table or a table variable."""
        return self.name.startswith(("#", "@"))


@dataclass(frozen=True, slots=True)
class Output:
    """One column of a table or query. `node` is the expression, if it is a projection."""

    name: str
    value: Value
    node: exp.Expr | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class Parameter:
    """A parameter of a procedure or function."""

    name: str
    type: str
    default: str | int | float | None = None
    is_output: bool = False


@dataclass(frozen=True, slots=True)
class ResultColumn:
    """A column of a result set, as people see it."""

    name: str
    type: str
    nullable: bool


@dataclass(frozen=True, slots=True)
class ResultSet:
    """The columns that one query returns to the caller."""

    index: int
    columns: tuple[ResultColumn, ...]
    source: str = "inferred"  # or `described`, by the server


@dataclass(frozen=True)
class ModuleFacts:
    """Everything read from one view, procedure or function."""

    database: str
    schema: str
    name: str
    type: ModuleType
    parameters: tuple[Parameter, ...]
    result_sets: tuple[ResultSet, ...]
    features: dict[str, list[str] | bool]
    reads: tuple[str, ...]
    writes: tuple[str, ...]
    columns: tuple[str, ...]
    depends_on: tuple[str, ...]
    statements: int
    joins: int
    parse_status: Literal["complete", "partial"]
    review: tuple[str, ...]

    @property
    def full_name(self) -> str:
        """Return database, schema and name."""
        return f"{self.database}.{self.schema}.{self.name}"


@dataclass
class Used:
    """What the statements of one object touch. Collected while they are read."""

    reads: set[str] = field(default_factory=set)
    writes: set[str] = field(default_factory=set)
    columns: set[tuple[str, str]] = field(default_factory=set)  # full name of the table, column
    depends_on: set[str] = field(default_factory=set)
    review: dict[str, None] = field(default_factory=dict)  # a set that keeps its order

    partial: bool = False

    def note(self, text: str, *, partial: bool = False) -> None:
        """Add a reason why a person has to look. `partial`: something was not read."""
        self.review.setdefault(text)
        self.partial = self.partial or partial

    def add(self, other: Used) -> None:
        """Add what another object uses, because this one runs it."""
        self.reads |= other.reads
        self.writes |= other.writes
        self.columns |= other.columns
        self.depends_on |= other.depends_on


REMOTE_FUNCTIONS = ("openquery", "openrowset", "opendatasource")


def name_of(table: exp.Table) -> Name:
    """Return the name of a table as it is written. `#` and `@` stay part of it."""
    this = table.this
    parts = [table.catalog, table.db]
    if isinstance(this, exp.Parameter):
        return Name("", "", "", f"@{this.name}")
    if isinstance(this, exp.Dot):  # four parts
        parts += [item.name for item in this.flatten()]
    elif isinstance(this, exp.Identifier):
        mark = "#" if this.args.get("temporary") else "##" if this.args.get("global_") else ""
        parts.append(this.name if this.name.startswith("#") else f"{mark}{this.name}")
    else:
        parts.append(this.name)
    while len(parts) > 1 and not parts[0]:
        parts.pop(0)
    return Name.of(parts)


def function_name(node: exp.Expr) -> tuple[Name, exp.Anonymous] | None:
    """Return the name and the call of `dbo.f(x)` or `f(x)`."""
    if isinstance(node, exp.Anonymous):
        return Name("", "", "", node.name), node
    if not isinstance(node, exp.Dot) or not isinstance(node.expression, exp.Anonymous):
        return None
    parts = []
    for item in node.flatten():
        if not isinstance(item, exp.Identifier | exp.Var | exp.Anonymous):
            return None
        parts.append(item.name)
    return (Name.of(parts), node.expression) if len(parts) <= 4 else None


def written(node: exp.Expr) -> str:
    """Return an expression as short T-SQL, for messages. A text in it may hold a password."""
    hidden = node.transform(
        lambda item: (
            exp.Literal.string("...")
            if isinstance(item, exp.National) or (isinstance(item, exp.Literal) and item.is_string)
            else item
        )
    )
    text = hidden.sql(dialect=Legacy)
    return text if len(text) <= 60 else f"{text[:57]}..."
