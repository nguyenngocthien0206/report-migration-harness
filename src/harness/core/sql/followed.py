"""The parts of a canonical SELECT that `origins` follows, and what is refused."""

from __future__ import annotations

from collections.abc import Iterator

from sqlglot import exp

from harness.errors import CheckFailedError

# The parts of each construct that this module reads.
FOLLOWED: dict[type[exp.Expr], frozenset[str]] = {
    exp.Select: frozenset(
        {"with_", "expressions", "distinct", "from_", "joins", "where", "group", "having"}
        | {"qualify", "order", "limit", "offset"}
    ),
    exp.SetOperation: frozenset(
        {"with_", "this", "expression", "distinct", "order", "limit", "offset"}
    ),
    exp.Table: frozenset({"this", "alias"}),
    exp.Subquery: frozenset({"this", "alias"}),
    exp.Values: frozenset({"expressions", "alias"}),
    exp.From: frozenset({"this"}),
    exp.Join: frozenset({"this", "on", "using", "side", "kind"}),
    exp.Group: frozenset({"expressions"}),
    exp.Distinct: frozenset({"expressions"}),
    exp.Window: frozenset({"this", "partition_by", "order", "spec", "over"}),
}
SOURCES = (exp.Table, exp.Subquery, exp.Values)


def check_followed(written: exp.Expr) -> None:
    """Refuse a query with a part that nobody reads here."""
    for node in written.walk():
        for parts in (parts for kind, parts in FOLLOWED.items() if isinstance(node, kind)):
            if other := sorted(k for k, v in node.args.items() if v and k not in parts):
                raise CheckFailedError(f"`{node.key}` with `{other[0]}` is not followed.")
        if isinstance(node, exp.Table) and node.alias_column_names:
            raise CheckFailedError("A table alias with a column list is not followed.")
        if isinstance(node, exp.From | exp.Join) and not isinstance(node.this, SOURCES):
            raise CheckFailedError(f"`{node.this.key}` as a source is not followed.")
        if isinstance(node, exp.Subquery) and not isinstance(node.this, exp.Query | exp.Values):
            raise CheckFailedError("A table in parentheses is not followed.")


def meant(item: exp.Expr, query: exp.Expr) -> Iterator[exp.Expr]:
    """Yield what a part of `group by` or `order by` can mean: itself, a position or an alias.

    An engine may read a name as a column of the input or as an alias, so both count.
    """
    listed = query.expressions
    if isinstance(item, exp.Literal) and item.is_int:
        place = int(item.name)
        if 0 < place <= len(listed):
            yield listed[place - 1].unalias()
        return
    aliases = {part.alias.lower(): part.this for part in listed if isinstance(part, exp.Alias)}
    names = {column.name.lower() for column in item.find_all(exp.Column)}
    yield from (aliases[name] for name in sorted(names & aliases.keys()))
    if not (isinstance(item, exp.Column) and not item.table and item.name.lower() in aliases):
        yield item


def conditions(query: exp.Expr) -> Iterator[exp.Expr]:
    """Yield the conditions that decide which rows a SELECT has."""
    for name in ("where", "having", "qualify"):
        if (part := query.args.get(name)) is not None:
            yield part.this
    for join in query.args.get("joins") or []:
        if join.args.get("using"):  # sqlglot writes it as `on` when it knows both tables
            raise CheckFailedError("A join with `using` is not followed here. Write it with `on`.")
        if (part := join.args.get("on")) is not None:
            yield part
