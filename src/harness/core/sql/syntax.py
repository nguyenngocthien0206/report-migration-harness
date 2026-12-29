"""Syntax that canonical SQL forbids although the parser reads it (SPEC 7.1, 7.2)."""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping

from sqlglot import exp

from harness.core.sql.functions import name_of
from harness.core.sql.parse import line_of

PARAMETER_HINT = "Pass the value as a `:parameter` of the transform."
# Vendor syntax: the node and what to write instead.
VENDOR: dict[type[exp.Expr], tuple[str, str]] = {
    exp.Qualify: ("`qualify`", "Filter on the window column in an outer select."),
    exp.ILike: ("`ilike`", "Write `lower(x) like lower(pattern)`."),
    exp.RegexpLike: ("A regular expression", "Use `like`, or ask for a canonical function."),
    exp.RegexpILike: ("A regular expression", "Use `like`, or ask for a canonical function."),
    exp.Bracket: ("A subscript such as `x[1]`", "Canonical SQL has no arrays or maps."),
    exp.Interval: ("An interval", "Use `date_add` or `date_diff`."),
    exp.Pivot: ("`pivot`", "Write `sum(case when ... end)` per column."),
    exp.Lateral: ("`lateral`", "Use a join or a CTE."),
    exp.Unnest: ("`unnest`", "Canonical SQL has no arrays."),
    exp.TableSample: ("`tablesample`", "Canonical SQL is deterministic."),
    exp.Connect: ("`connect by`", "Use a recursive pattern outside canonical SQL, or ask."),
    exp.Lambda: ("A lambda", "Canonical SQL has no higher-order functions."),
    exp.Array: ("An array literal", "Canonical SQL has no arrays."),
    exp.Struct: ("A struct literal", "Canonical SQL has no structs."),
    exp.JSONExtract: ("A JSON path", "Read typed columns from the input contract."),
    exp.JSONExtractScalar: ("A JSON path", "Read typed columns from the input contract."),
    exp.CurrentUser: ("`current_user`", "The result must not depend on who runs it."),
    exp.AtTimeZone: ("`at time zone`", "Use `to_local` or `to_utc`."),
    exp.Parameter: ("An `@` variable", "Write `:name` and declare it in the transform."),
    exp.SessionParameter: ("A session variable", "Write `:name` and declare it in the transform."),
    exp.WithTableHint: ("A table hint", "Remove it; bindings tune queries."),
    exp.Collate: ("`collate`", "Compare `lower(...)` values, or ask for a canonical function."),
    exp.SimilarTo: ("`similar to`", "Use `like`."),
    exp.Glob: ("`glob`", "Use `like`."),
    exp.DPipe: ("`||`", "Use `concat`."),
    exp.Mod: ("`%`", "Ask for a canonical function."),
    exp.NullSafeEQ: ("A null-safe comparison", "Write `a = b or (a is null and b is null)`."),
    exp.Filter: ("`filter (where ...)`", "Write `sum(case when ... then x end)`."),
}
# Every other node that is not a function call. Anything missing here fails, so syntax that the
# parser learns later is refused until someone reviews it. Calls are checked against the catalog.
ALLOWED: frozenset[type[exp.Expr]] = frozenset(
    {
        *(exp.Select, exp.From, exp.Join, exp.Where, exp.Group, exp.Having, exp.Order),
        *(exp.Ordered, exp.Limit, exp.With, exp.CTE, exp.TableAlias, exp.Subquery),
        *(exp.Union, exp.Except, exp.Intersect, exp.Values, exp.Tuple, exp.Distinct),
        *(exp.Table, exp.Column, exp.Identifier, exp.Alias, exp.Star, exp.Placeholder),
        *(exp.Literal, exp.Null, exp.Boolean, exp.DataType, exp.DataTypeParam),
        *(exp.Paren, exp.Neg, exp.Not, exp.And, exp.Or, exp.Is, exp.In, exp.Between, exp.Like),
        *(exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE),
        *(exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Window, exp.WindowSpec, exp.Any, exp.All),
    }
)
# Read as columns, but they are the clock of the session.
CLOCK_NAMES = frozenset({"sysdate", "systimestamp", "localtimestamp", "localtime", "getdate"})
# Read as columns or functions without parentheses, but they name who runs the query, or where.
SESSION_NAMES = frozenset(
    {"user", "session_user", "system_user", "current_role", "current_schema"}
    | {"current_catalog", "current_database"}
)
SESSION_HINT = "The result must not depend on who runs it; qualify a column of that name."
# Function nodes that are syntax rather than calls. Clocks are reported from their tokens.
SYNTAX_FUNCTIONS = (exp.Anonymous, exp.Case, exp.Cast, exp.Exists, exp.If)
CLOCK_FUNCTIONS = frozenset(
    {"current_date", "current_time", "current_timestamp", "current_datetime"}
    | {"localtime", "localtimestamp"}
)
DATES = frozenset({"date", "timestamp"})
COMPARISONS = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between, exp.In)

type Problem = tuple[int | None, str, str]


def syntax_problems(
    query: exp.Query, columns: Mapping[str, str], calls: Collection[str] = ()
) -> Iterator[Problem]:
    """Yield (line, message, hint) for forbidden syntax.

    `columns` maps input columns to logical types. `calls` names the catalog functions and the
    calls written with parentheses, which the catalog check reports already.
    """
    # A CTE or subquery may reuse the name of an input column for another value.
    inner = {
        alias.alias
        for select in query.find_all(exp.Select)
        if select is not query
        for alias in select.expressions
        if isinstance(alias, exp.Alias)
    }
    columns = {name: kind for name, kind in columns.items() if name not in inner}
    refused: set[int] = set()
    for node in query.walk():
        if node.parent is not None and id(node.parent) in refused:
            refused.add(id(node))  # one finding for a refused construct, not one per part
            continue
        problems = list(_node_problems(node, columns, calls))
        if problems and not isinstance(node, (*COMPARISONS, exp.Add, exp.Sub)):
            refused.add(id(node))
        yield from problems


def _node_problems(
    node: exp.Expr, columns: Mapping[str, str], calls: Collection[str]
) -> Iterator[Problem]:
    kind = VENDOR.get(type(node))
    if kind is not None:
        yield line_of(node), f"{kind[0]} is not canonical SQL.", kind[1]
    elif isinstance(node, exp.Distinct) and node.args.get("on") is not None:
        yield line_of(node), "`distinct on` is not canonical SQL.", "Use `row_number()`."
    elif isinstance(node, exp.Table) and node.alias_column_names:
        message = "A column list after a table alias renames columns by their place."
        yield line_of(node), message, "Rename with `as` in a SELECT."
    elif isinstance(node, exp.Join) and not isinstance(node.parent, exp.Select):
        message = "A join inside another join is not canonical SQL."
        yield line_of(node), message, "Write one join after the other, or use a `with` query."
    elif isinstance(node, exp.SetOperation) and node.args.get("by_name"):
        yield line_of(node), "`by name` is not canonical SQL.", "List the columns in one order."
    elif isinstance(node, exp.Group) and node.args.get("all"):
        yield line_of(node), "`group by all` is not canonical SQL.", "List the columns."
    elif isinstance(node, exp.With) and node.args.get("recursive"):
        yield line_of(node), "`with recursive` is not canonical SQL.", "Ask a human."
    elif isinstance(node, exp.Column) and not node.table and node.name in CLOCK_NAMES:
        message = f"`{node.name}` makes the result depend on the clock."
        yield line_of(node), message, PARAMETER_HINT
    elif isinstance(node, exp.Column) and not node.table and node.name.lower() in SESSION_NAMES:
        yield line_of(node), f"`{node.name}` names the session.", SESSION_HINT
    elif isinstance(node, exp.Func) and _bare_function(node, calls):
        name = name_of(node)
        hint = SESSION_HINT if name in SESSION_NAMES else "Use a function of the catalog."
        yield line_of(node), f"`{_snippet(node)}` is not canonical SQL.", hint
    elif isinstance(node, COMPARISONS):
        yield from _string_dates(node, columns)
    elif isinstance(node, exp.Add | exp.Sub):
        yield from _date_arithmetic(node, columns)
    elif not isinstance(node, exp.Func) and type(node) not in ALLOWED:
        message = f"`{_snippet(node)}` is not canonical SQL."
        yield line_of(node), message, "Write it with the syntax in docs/en/canonical-sql.md."


def _bare_function(node: exp.Func, calls: Collection[str]) -> bool:
    """Tell whether a function node is none of the calls the catalog check sees."""
    if isinstance(node, SYNTAX_FUNCTIONS) or type(node) in ALLOWED:  # `and`, `or` are functions
        return False
    name = name_of(node)
    return name not in calls and name not in CLOCK_FUNCTIONS


def _logical(node: exp.Expr | None, columns: Mapping[str, str]) -> str | None:
    """The logical type of a column of an input, or of a typed literal such as `date '...'`."""
    if isinstance(node, exp.Column):
        return columns.get(node.name)
    if isinstance(node, exp.Cast) and isinstance(node.this, exp.Literal):
        kind = node.to.this
        return (
            "date"
            if kind == exp.DataType.Type.DATE
            else ("timestamp" if kind == exp.DataType.Type.TIMESTAMP else None)
        )
    return None


def _snippet(node: exp.Expr) -> str:
    text = " ".join(node.sql().split())
    return text if len(text) <= 40 else f"{text[:37]}..."


def _string_dates(node: exp.Expr, columns: Mapping[str, str]) -> Iterator[Problem]:
    """A string compared with a date or timestamp column is an implicit cast."""
    sides = [node.this, node.args.get("expression"), node.args.get("low"), node.args.get("high")]
    sides += list(node.args.get("expressions") or [])
    dated = [side for side in sides if _logical(side, columns) in DATES]
    texts = [side for side in sides if isinstance(side, exp.Literal) and side.is_string]
    if dated and texts:
        message = f"`{node.sql()}` compares a {_logical(dated[0], columns)} with text."
        hint = f"Write `cast({texts[0].sql()} as {_logical(dated[0], columns)})`."
        yield line_of(node), message, hint


def _date_arithmetic(node: exp.Expr, columns: Mapping[str, str]) -> Iterator[Problem]:
    sides = (node.this, node.args.get("expression"))
    if any(_logical(side, columns) in DATES for side in sides):
        message = f"`{node.sql()}` does arithmetic on a date."
        yield line_of(node), message, "Use `date_add` or `date_diff`."
