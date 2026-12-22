"""Corrections of T-SQL meaning that the transpiler does not keep (docs/REFERENCES.md, Q-076).

`mark` runs on the T-SQL tree, where the types are known, and wraps what needs a correction in
a call of a `harness_*` placeholder. The text goes through the transpiler, which translates what
is inside the calls; `expand` then writes each placeholder as reference engine SQL.

| T-SQL | transpiled as | corrected to |
| --- | --- | --- |
| `CAST`, `CONVERT` to `char(n)`, `varchar(n)` | a cast that ignores n | cut to n, `char` padded |
| `CONVERT(..., d, style)` of a date | a format of the whole value | the style's format, cut |
| decimal `/` decimal | a floating point division | exact, digits after the scale cut |
| int `/` int | a floating point division | whole, toward zero |
| text `+` text | an addition | `||` |
| `AVG` of int or decimal | a floating point average | as SQL Server: whole, or exact |
| `DATEADD` of a `date` | a timestamp | a date |
| `DATEADD(..., 0)`, `DATEDIFF(..., 0, ...)` | a number | 1900-01-01 |
| `CROSS`/`OUTER APPLY` | a lateral join without `ON` | `ON TRUE` |
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable

from sqlglot import exp

from harness.core.sql.tsql.emulation.inference import Types
from harness.core.sql.tsql.types import DATES, INTEGERS, MAX, MONEY, SqlType, as_decimal
from harness.core.sql.tsql.types import type_of_node as legacy_type
from harness.errors import ConfigError

PREFIX = "harness_"
EXACT = (*INTEGERS, "decimal", *MONEY)
BASE_DATE = dt.date(1900, 1, 1)  # day 0 of `datetime`
# Date styles of CONVERT to text: style -> format of a time stamp, format of a date (REFERENCES).
STYLES = {
    20: ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"),
    23: ("%Y-%m-%d", "%Y-%m-%d"),
    112: ("%Y%m%d", "%Y%m%d"),
    120: ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"),
}
ISO = 126  # yyyy-mm-ddThh:mi:ss.mmm; the milliseconds only when they are not 0
TEXT_TO_DATE = (None, 20, 21, 23, 120, 121, 126)  # ISO texts, which a cast reads
HELP = "Write a reviewed `legacy/emulation.sql` for this object (LGC-001), or use mode `live`."


def _call(name: str, *args: exp.Expr) -> exp.Anonymous:
    return exp.Anonymous(this=f"{PREFIX}{name}", expressions=list(args))


def _number(value: int) -> exp.Expr:
    return exp.Literal.number(value)


def _style(node: exp.Expr) -> int | None:
    style = node.args.get("style")
    if style is None:
        return None
    if not isinstance(style, exp.Literal) or style.is_string:
        raise ConfigError(f"`{node.sql(dialect='tsql')}`: the style is not a number. {HELP}")
    return int(style.name)


def mark(tree: exp.Expr, types: Types) -> exp.Expr:
    """Wrap every node that needs a correction. The tree is changed in place and returned."""

    def kind(node: exp.Expr | None) -> SqlType | None:
        return None if node is None else types.get(id(node))

    def visit(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Div):
            return _divide(node, kind(node), kind(node.left), kind(node.right))
        if isinstance(node, exp.Add):
            one, two = kind(node.left), kind(node.right)
            if one is not None and two is not None and one.is_text and two.is_text:
                return _call("concat", node.left, node.right)
        if isinstance(node, exp.Convert | exp.Cast):
            return _convert(node, kind)
        if isinstance(node, exp.Anonymous):
            return _function(node, kind)
        if isinstance(node, exp.Window):
            return _window(node)
        if isinstance(node, exp.Select):
            _check_top(node)
        return node

    return _bottom_up(tree, visit, types)


def _window(node: exp.Window) -> exp.Expr:
    """Give the window of an `AVG` that became SUM / COUNT to both of them."""
    inner = node.this
    if not isinstance(inner, exp.Anonymous) or inner.name not in (
        f"{PREFIX}intdiv",
        f"{PREFIX}div",
    ):
        return node  # a division cannot carry OVER: only a rewritten AVG gets here
    args = list(inner.expressions)
    for position in (0, 1):
        windowed = node.copy()
        windowed.set("this", args[position])
        args[position] = windowed
    return _call(inner.name.removeprefix(PREFIX), *args)


def _bottom_up(
    tree: exp.Expr, visit: Callable[[exp.Expr], exp.Expr], types: Types | None = None
) -> exp.Expr:
    """Apply `visit` to every node, children first. A new node keeps the type of the old one."""
    nodes = list(tree.walk(bfs=False))  # also keeps the old nodes alive, so no id comes back
    for node in reversed(nodes):
        # The place is read first: a new node may hold the old one, which then has a new parent.
        parent, key, index = node.parent, node.arg_key, node.index
        new = visit(node)
        if new is node:
            continue
        if types is not None:
            types[id(new)] = types.get(id(node))
        if parent is None or key is None:
            tree = new
        else:
            parent.set(key, new, index)
    return tree


def _divide(
    node: exp.Div, result: SqlType | None, left: SqlType | None, right: SqlType | None
) -> exp.Expr:
    if left is None or right is None or result is None:
        return node  # not known: the engine divides as it does
    if left.name in INTEGERS and right.name in INTEGERS:
        return _call("intdiv", node.left, node.right)
    one, two = as_decimal(left), as_decimal(right)
    if result.name != "decimal" or one is None or two is None:
        return node
    sizes = (one.scale or 0, two.scale or 0, result.precision or 38, result.scale or 0)
    return _call("div", node.left, node.right, *map(_number, sizes))


def _convert(node: exp.Convert | exp.Cast, kind: Callable[[exp.Expr], SqlType | None]) -> exp.Expr:
    is_convert = isinstance(node, exp.Convert)
    target = legacy_type(node.this if is_convert else node.args.get("to"), cast=True)
    value = node.expression if is_convert else node.this
    style = _style(node) if is_convert else None
    if target is None:
        return node
    source = kind(value)
    if target.is_text:
        text = _as_text(node, value, source, style)
        size = MAX if target.length == MAX else (target.length or 30)
        fixed = target.name in ("char", "nchar")
        return _call("text", text, _number(size), _number(int(fixed)))
    if target.name in DATES and source is not None and source.is_text:
        if style == 112:
            return _call("strptime", value, exp.Literal.string("%Y%m%d"), _number(_is_date(target)))
        if style not in TEXT_TO_DATE:
            raise ConfigError(
                f"`{node.sql(dialect='tsql')}`: style {style} is not emulated. {HELP}"
            )
    if not is_convert:
        return node
    return exp.Cast(this=value, to=node.this)


def _is_date(kind: SqlType) -> int:
    return int(kind.name == "date")


def _as_text(
    node: exp.Expr, value: exp.Expr, source: SqlType | None, style: int | None
) -> exp.Expr:
    """The text that SQL Server writes for a value before it is cut to the length."""
    written = node.sql(dialect="tsql")
    if source is not None and source.name in DATES and source.name != "time":
        only_date = source.name == "date"
        if style in STYLES:
            pattern = STYLES[style][1 if only_date else 0]
            return _call("format", value, exp.Literal.string(pattern))
        if style == ISO and source.name in ("date", "datetime", "smalldatetime"):
            return _call("iso", value, _number(int(only_date)))
        raise ConfigError(f"`{written}`: style {style} of `{source}` is not emulated. {HELP}")
    if source is not None and source.name in ("float", "real"):
        raise ConfigError(f"`{written}`: SQL Server writes floats its own way. {HELP}")
    if style not in (None, 0) and not (source is not None and source.is_text):
        raise ConfigError(f"`{written}`: style {style} is not emulated. {HELP}")
    return value


def _function(node: exp.Anonymous, kind: Callable[[exp.Expr], SqlType | None]) -> exp.Expr:
    name = node.name.lower()
    args = node.expressions
    if name in ("dateadd", "datediff", "datediff_big") and len(args) == 3:
        for position in (1, 2) if name != "dateadd" else (2,):
            if isinstance(args[position], exp.Literal) and not args[position].is_string:
                args[position].replace(_day(int(args[position].name)))
        if name == "dateadd" and (found := kind(args[2])) is not None and found.name == "date":
            return exp.Cast(this=node, to=exp.DataType.build("date"))
    if name == "avg" and len(args) == 1 and not isinstance(args[0], exp.Distinct):
        found = kind(args[0])
        total = exp.Anonymous(this="SUM", expressions=[args[0].copy()])
        count = exp.Anonymous(this="COUNT", expressions=[args[0].copy()])
        if found is not None and found.name in INTEGERS:
            return _call("intdiv", total, count)
        if found is not None and (number := as_decimal(found)) is not None:
            scale = max(number.scale or 0, 6)
            sizes = (number.scale or 0, 0, 38, scale)
            return _call("div", total, count, *map(_number, sizes))
    return node


def _day(number: int) -> exp.Expr:
    day = BASE_DATE + dt.timedelta(days=number)
    return exp.Cast(this=exp.Literal.string(day.isoformat()), to=exp.DataType.build("datetime"))


def _check_top(node: exp.Select) -> None:
    limit = node.args.get("limit")
    if isinstance(limit, exp.Fetch) or (
        limit is not None and (limit.args.get("percent") or limit.args.get("with_ties"))
    ):
        raise ConfigError(f"`TOP ... PERCENT` and `WITH TIES` are not emulated. {HELP}")


# --- after the transpiler -------------------------------------------------------------------


def expand(tree: exp.Expr) -> exp.Expr:
    """Write every placeholder as reference engine SQL, and close lateral joins."""

    def visit(node: exp.Expr) -> exp.Expr:
        if isinstance(node, exp.Join) and isinstance(node.this, exp.Lateral):
            _close(node)
        if isinstance(node, exp.Anonymous) and node.name.lower().startswith(PREFIX):
            return BUILDERS[node.name.lower().removeprefix(PREFIX)](*node.expressions)
        return node

    return _bottom_up(tree, visit)


def _close(join: exp.Join) -> None:
    """`CROSS APPLY` is an inner lateral join, `OUTER APPLY` a left one; both join on true."""
    lateral = join.this
    applied = lateral.args.pop("cross_apply", None)
    if applied is not None:
        join.set("kind" if applied else "side", "INNER" if applied else "LEFT")
    if join.args.get("on") is None:
        join.set("on", exp.true())


def _int(node: exp.Expr) -> int:
    return int(node.name)


def _hugeint(node: exp.Expr) -> exp.Expr:
    return exp.Cast(this=node, to=exp.DataType.build("hugeint", dialect="duckdb"))


def _power(digits: int) -> exp.Expr:
    return _hugeint(_number(10**digits))


def _exact_divide(
    left: exp.Expr, right: exp.Expr, s1: exp.Expr, s2: exp.Expr, p: exp.Expr, s: exp.Expr
) -> exp.Expr:
    """`left / right` cut to scale s, in whole numbers: SQL Server does not round (REFERENCES)."""
    one, two, precision, scale = _int(s1), _int(s2), _int(p), _int(s)
    top = _hugeint(exp.Mul(this=exp.Paren(this=left), expression=_number(10**one)))
    bottom = _hugeint(exp.Mul(this=exp.Paren(this=right), expression=_number(10**two)))
    shift = scale + two - one
    if shift >= 0:
        top = exp.Mul(this=top, expression=_power(shift))
    else:
        bottom = exp.Mul(this=bottom, expression=_power(-shift))
    whole = exp.IntDiv(this=exp.Paren(this=top), expression=exp.Paren(this=bottom))
    value: exp.Expr = exp.Cast(this=whole, to=exp.DataType.build("DECIMAL(38,0)"))
    if scale:
        step = exp.Cast(
            this=exp.Literal.string(f"0.{'0' * (scale - 1)}1"),
            to=exp.DataType.build(f"DECIMAL({scale + 1},{scale})"),
        )
        value = exp.Mul(this=value, expression=step)
    return exp.Cast(this=value, to=exp.DataType.build(f"DECIMAL({precision},{scale})"))


def _text(value: exp.Expr, size: exp.Expr, fixed: exp.Expr) -> exp.Expr:
    text: exp.Expr = exp.Cast(this=value, to=exp.DataType.build("varchar"))
    length = _int(size)
    if length == MAX:
        return text
    text = exp.Anonymous(this="LEFT", expressions=[text, _number(length)])
    if _int(fixed):
        text = exp.Anonymous(
            this="RPAD", expressions=[text, _number(length), exp.Literal.string(" ")]
        )
    return text


def _format(value: exp.Expr, pattern: exp.Expr) -> exp.Expr:
    return exp.Anonymous(this="STRFTIME", expressions=[value, pattern])


def _iso(value: exp.Expr, only_date: exp.Expr) -> exp.Expr:
    if _int(only_date):
        return _format(value, exp.Literal.string("%Y-%m-%d"))
    seconds = _format(value.copy(), exp.Literal.string("%Y-%m-%dT%H:%M:%S"))
    millis = _format(value.copy(), exp.Literal.string("%g"))
    fraction = exp.Case(
        ifs=[
            exp.If(
                this=exp.EQ(this=millis.copy(), expression=exp.Literal.string("000")),
                true=exp.Literal.string(""),
            )
        ],
        default=exp.DPipe(this=exp.Literal.string("."), expression=millis),
    )
    return exp.DPipe(this=seconds, expression=exp.Paren(this=fraction))


def _strptime(value: exp.Expr, pattern: exp.Expr, only_date: exp.Expr) -> exp.Expr:
    parsed = exp.Anonymous(this="STRPTIME", expressions=[value, pattern])
    target = "date" if _int(only_date) else "timestamp"
    return exp.Cast(this=parsed, to=exp.DataType.build(target))


BUILDERS: dict[str, Callable[..., exp.Expr]] = {
    "concat": lambda one, two: exp.DPipe(this=one, expression=two),
    "intdiv": lambda one, two: exp.IntDiv(this=exp.Paren(this=one), expression=exp.Paren(this=two)),
    "div": _exact_divide,
    "text": _text,
    "format": _format,
    "iso": _iso,
    "strptime": _strptime,
}
