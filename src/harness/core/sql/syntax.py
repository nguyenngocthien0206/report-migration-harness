"""Syntax that canonical SQL forbids although the parser reads it (SPEC 7.1, 7.2)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from sqlglot import exp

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
}
# Read as columns, but they are the clock of the session.
CLOCK_NAMES = frozenset({"sysdate", "systimestamp", "localtimestamp", "localtime", "getdate"})
DATES = frozenset({"date", "timestamp"})
COMPARISONS = (exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Between, exp.In)

type Problem = tuple[int | None, str, str]


def syntax_problems(query: exp.Query, columns: Mapping[str, str]) -> Iterator[Problem]:
    """Yield (line, message, hint) for forbidden syntax. `columns` maps input columns to types."""
    for node in query.walk():
        kind = VENDOR.get(type(node))
        if kind is not None:
            yield line_of(node), f"{kind[0]} is not canonical SQL.", kind[1]
        elif isinstance(node, exp.Distinct) and node.args.get("on") is not None:
            yield line_of(node), "`distinct on` is not canonical SQL.", "Use `row_number()`."
        elif isinstance(node, exp.Group) and node.args.get("all"):
            yield line_of(node), "`group by all` is not canonical SQL.", "List the columns."
        elif isinstance(node, exp.Column) and not node.table and node.name in CLOCK_NAMES:
            message = f"`{node.name}` makes the result depend on the clock."
            yield line_of(node), message, PARAMETER_HINT
        elif isinstance(node, COMPARISONS):
            yield from _string_dates(node, columns)
        elif isinstance(node, exp.Add | exp.Sub):
            yield from _date_arithmetic(node, columns)


def _logical(node: exp.Expr | None, columns: Mapping[str, str]) -> str | None:
    return columns.get(node.name) if isinstance(node, exp.Column) else None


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
