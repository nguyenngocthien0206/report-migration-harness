"""One SELECT that an agent wrote: is it only a SELECT, and which tables does it read?

Every table is replaced by a query of the caller, which shows masked values only. So nothing in the
SELECT, wherever it stands, can see a raw value. What is not known to be harmless is refused: a
function outside `FUNCTIONS`, a table function, a parameter, or a node that this module does not
expect.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from harness.errors import RefusedError

# Functions that only compute from their arguments. Everything else is refused by name: functions
# that read files, settings, the environment, the session or the catalog, and any new one.
FUNCTIONS: frozenset[str] = frozenset(
    {
        *("Abs", "And", "AnyValue", "ApproxDistinct", "ArrayAgg", "Avg", "Case", "Cast", "Ceil"),
        *("Coalesce", "Concat", "ConcatWs", "Corr", "Count", "CountIf", "CumeDist", "Date"),
        *("DateAdd", "DateDiff", "DateFromParts", "DateSub", "DateTrunc", "Day", "DayOfMonth"),
        *("DayOfWeek", "DayOfWeekIso", "DayOfYear", "DenseRank", "Exists", "Exp", "Extract"),
        *("First", "FirstValue", "Floor", "GenerateDateArray", "Greatest", "GroupConcat", "Hour"),
        *("If", "Initcap", "IsInf", "IsNan", "Lag", "Last", "LastDay", "LastValue", "Lead"),
        *("Least", "Left", "Length", "Ln", "Log", "LogicalAnd", "LogicalOr", "Lower", "Max"),
        *("Median", "Min", "Minute", "Month", "NthValue", "Ntile", "Nullif", "Or", "Pad"),
        *("PercentRank", "PercentileCont", "PercentileDisc", "Pow", "Quantile", "Quarter"),
        *("Rank", "RegexpExtract", "RegexpILike", "RegexpLike", "RegexpReplace", "Repeat"),
        *("Replace", "Reverse", "Right", "Round", "RowNumber", "SafeDivide", "Second", "Sign"),
        *("SplitPart", "Sqrt", "StartsWith", "Stddev", "StddevPop", "StddevSamp", "StrPosition"),
        *("StrToDate", "StrToTime", "Substring", "Sum", "TimeToStr", "Timestamp", "TimestampAdd"),
        *("TimestampDiff", "TimestampTrunc", "Translate", "Trim", "TryCast", "TsOrDsAdd"),
        *("TsOrDsDiff", "TsOrDsToDate", "TsOrDsToTimestamp", "Unnest", "Upper", "Variance"),
        *("VariancePop", "Week", "WeekOfYear", "Xor", "Year"),
    }
)
# Harmless functions that the parser does not know by a class of its own.
PLAIN = frozenset(
    {"contains", "ends_with", "make_date", "monthname", "strftime", "week", "weekday"}
)
SYNTAX: tuple[type[exp.Expr], ...] = (
    *(exp.Query, exp.With, exp.CTE, exp.From, exp.Join, exp.Where, exp.Group, exp.Having),
    *(exp.Order, exp.Ordered, exp.Limit, exp.Offset, exp.Fetch, exp.Qualify, exp.Distinct),
    *(exp.Table, exp.TableAlias, exp.Column, exp.Identifier, exp.Alias, exp.Star, exp.Dot),
    *(exp.Literal, exp.Null, exp.Boolean, exp.DataType, exp.DataTypeParam, exp.Interval, exp.Var),
    *(exp.Binary, exp.Unary, exp.In, exp.Between, exp.Tuple, exp.Values, exp.Lateral),
    *(exp.Window, exp.WindowSpec, exp.WithinGroup, exp.Filter, exp.Any, exp.All, exp.IgnoreNulls),
    *(exp.RespectNulls, exp.AtTimeZone, exp.Collate, exp.Escape, exp.GroupingSets, exp.Rollup),
    *(exp.Cube, exp.WithTableHint),
)
# A part of a table reference that would change what is read.
ODD = ("version", "changes", "partition", "pattern", "when", "only", "rows_from")
SESSION = frozenset(
    {"user", "session_user", "system_user", "current_role", "current_schema", "current_user"}
    | {"current_catalog", "current_database"}
)


@dataclass(frozen=True, slots=True)
class TableName:
    """A table as the SELECT names it. `schema` is empty when it names none."""

    catalog: str
    schema: str
    name: str

    def __str__(self) -> str:
        """Write the name with its schema."""
        return ".".join(part for part in (self.catalog, self.schema, self.name) if part)


# Returns the masked query that stands in for a table, in the dialect of the SELECT.
type Replace = Callable[[TableName], str]


def masked_select(text: str, dialect: str, replace: Replace) -> str:
    """Check a SELECT and return it with every table replaced by its masked query."""
    tree = _parsed(text, dialect)
    for node in tree.walk():
        _check(node)
    tables = [table for table in tree.find_all(exp.Table) if not _is_cte(table)]
    for table in tables:
        name = TableName(table.catalog, table.db, table.name)
        query = sqlglot.parse_one(replace(name), read=dialect)
        alias = table.args.get("alias") or exp.TableAlias(this=table.this.copy())
        inner = exp.Subquery(this=query, alias=alias.copy(), joins=table.args.get("joins"))
        table.replace(inner)
    for column in tree.find_all(exp.Column):
        if column.args.get("db") is not None:  # `dbo.Orders.Id`: the subquery has a plain name
            column.set("db", None)
            column.set("catalog", None)
    return tree.sql(dialect=dialect)


@dataclass(frozen=True, slots=True)
class Named:
    """The columns that a SELECT asks for by name, in lower case, and whether it has a `*`."""

    columns: frozenset[str]
    star: bool


def names_in(text: str, dialect: str) -> Named:
    """Return what a SELECT names, wherever it stands. `count(*)` is no star."""
    tree = _parsed(text, dialect)
    names = {item.name.lower() for item in tree.find_all(exp.Identifier)}
    stars = (item for item in tree.find_all(exp.Star) if not isinstance(item.parent, exp.Count))
    # `select t from orders t` returns the whole row.
    rows = {table.alias_or_name.lower() for table in tree.find_all(exp.Table)}
    whole = (c for c in tree.find_all(exp.Column) if not c.table and c.name.lower() in rows)
    return Named(frozenset(names), any(True for _ in (*stars, *whole)))


def _parsed(text: str, dialect: str) -> exp.Query:
    try:
        trees = [tree for tree in sqlglot.parse(text, read=dialect) if tree is not None]
    except SqlglotError as error:
        # The message quotes only the text of the agent.
        raise RefusedError(f"The query cannot be read: {str(error).splitlines()[0]}") from None
    if len(trees) != 1:
        raise RefusedError(f"Send exactly one SELECT; this text has {len(trees)} statements.")
    tree = trees[0]
    if not isinstance(tree, exp.Query):
        raise RefusedError(f"Only a SELECT is allowed here, not {tree.key.upper()}.")
    return tree


def _check(node: exp.Expr) -> None:
    """Refuse what is not known to be harmless."""
    if isinstance(node, exp.Anonymous):
        if node.name.lower() not in PLAIN:
            raise RefusedError(f"The function `{node.name}` is not allowed in a query.")
        return
    if isinstance(node, exp.Func) and not isinstance(node, SYNTAX):
        if type(node).__name__ not in FUNCTIONS:
            raise RefusedError(f"The function `{node.sql_name().lower()}` is not allowed here.")
        return
    if isinstance(node, exp.Placeholder | exp.Parameter | exp.SessionParameter):
        raise RefusedError("A query takes no parameters. Write the value.")
    if isinstance(node, exp.Into):
        raise RefusedError("SELECT INTO writes a table. Only reading is allowed.")
    if not isinstance(node, SYNTAX):
        raise RefusedError(f"`{node.key}` is not allowed in a query.")
    if isinstance(node, exp.Table):
        if not isinstance(node.this, exp.Identifier):
            raise RefusedError("Read from a table by its name, not from a function.")
        if any(node.args.get(part) for part in ODD) or node.args.get("pivots"):
            raise RefusedError("A table is read by its plain name, without extra clauses.")
    if isinstance(node, exp.Column) and not node.table and node.name.lower() in SESSION:
        quoted = isinstance(node.this, exp.Identifier) and node.this.quoted
        if not quoted:
            raise RefusedError(f"`{node.name}` asks who runs the query. That is not allowed.")


def _is_cte(table: exp.Table) -> bool:
    """Tell whether a table is a CTE that is visible where it stands (SQL scoping)."""
    if table.db or table.catalog:
        return False
    wanted = table.name.lower()
    node: exp.Expr | None = table
    inside: exp.Expr | None = None  # the CTE of the current WITH that holds the table
    while node is not None:
        parent = node.parent
        if isinstance(node, exp.CTE):
            inside = node
        elif not isinstance(node, exp.With):
            scope = node.args.get("with_") or node.args.get("with")
            if isinstance(scope, exp.With):
                names = [cte.alias.lower() for cte in scope.expressions]
                if inside is not None and inside.parent is scope:
                    index = next(i for i, cte in enumerate(scope.expressions) if cte is inside)
                    names = names[: index + 1 if scope.args.get("recursive") else index]
                if wanted in names:
                    return True
            inside = None
        node = parent
    return False
