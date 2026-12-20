"""Results of the built-in T-SQL functions, from arguments whose types are known."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import NamedTuple

from sqlglot import exp

from harness.core.sql.tsql.types import (
    BIGINT,
    DATES,
    FLOAT,
    INT,
    INTEGERS,
    MAX,
    MONEY,
    SqlType,
    as_decimal,
    can_fail,
    common_type,
    decimal,
    text_type,
)


class Value(NamedTuple):
    """What an expression returns. No type means that it is not known."""

    type: SqlType | None
    nullable: bool = True


UNKNOWN = Value(None)
DATETIME = SqlType("datetime")
# Results that do not depend on the arguments. Only the clocks are never null.
FIXED: dict[str, Value] = {
    **dict.fromkeys(
        (
            "ascii", "checksum", "count", "datalength", "datediff", "datepart", "day", "grouping",
            "isdate", "isjson", "isnumeric", "month", "object_id", "patindex", "unicode", "year",
        ),
        Value(INT),
    ),
    **dict.fromkeys(
        (
            "acos", "asin", "atan", "atn2", "cos", "cot", "cume_dist", "exp", "log", "log10",
            "percent_rank", "pi", "rand", "sin", "sqrt", "square", "stdev", "stdevp", "tan",
            "var", "varp",
        ),
        Value(FLOAT),
    ),
    **dict.fromkeys(
        ("count_big", "datediff_big", "dense_rank", "ntile", "rank", "row_number"), Value(BIGINT)
    ),
    **dict.fromkeys(
        ("db_name", "object_name", "schema_name", "suser_sname", "user_name"),
        Value(text_type(128, unicode=True)),
    ),
    "char": Value(text_type(1, fixed=True)),
    "datename": Value(text_type(30, unicode=True)),
    "eomonth": Value(SqlType("date")),
    "format": Value(text_type(4000, unicode=True)),
    "getdate": Value(DATETIME, False),
    "getutcdate": Value(DATETIME, False),
    "hashbytes": Value(SqlType("varbinary", length=8000)),
    "nchar": Value(text_type(1, unicode=True, fixed=True)),
    "json_value": Value(text_type(4000, unicode=True)),
    "newid": Value(SqlType("uniqueidentifier")),
    "quotename": Value(text_type(258, unicode=True)),
    "scope_identity": Value(decimal(38, 0)),
    "sysdatetime": Value(SqlType("datetime2", scale=7), False),
    "sysdatetimeoffset": Value(SqlType("datetimeoffset", scale=7), False),
    "sysutcdatetime": Value(SqlType("datetime2", scale=7), False),
}  # fmt: skip
# Functions whose first argument is a date part, not a column.
DATE_PARTS = frozenset({"dateadd", "datediff", "datediff_big", "datename", "datepart", "datetrunc"})
# Room that `CONCAT` gives to a value that is no text.
CONCAT_LENGTHS = {
    "bigint": 24, "bit": 1, "date": 40, "datetime": 40, "datetime2": 40, "decimal": 41,
    "float": 23, "int": 12, "money": 40, "real": 23, "smallint": 12, "time": 40, "tinyint": 12,
    "uniqueidentifier": 40,
}  # fmt: skip

type Handler = Callable[[Sequence[exp.Expr], Sequence[Value]], Value]


def is_null(node: exp.Expr) -> bool:
    """Tell whether an expression is the word `NULL`."""
    return isinstance(node.unnest(), exp.Null)


def is_number(node: exp.Expr) -> bool:
    """Tell whether an expression is a number as written."""
    return isinstance(node, exp.Literal) and not node.is_string


def decimal_operand(node: exp.Expr, value: SqlType, other: SqlType) -> SqlType | None:
    """Return the decimal that stands for an operand next to a decimal."""
    inner = node.unnest()
    if isinstance(inner, exp.Neg):
        inner = inner.this
    if value.name in INTEGERS and is_number(inner):
        return decimal(max(1, len(inner.name.lstrip("0"))), 0)
    return other if value.name == "bit" else as_decimal(value)


def joined(texts: Sequence[SqlType]) -> SqlType:
    """Return the type of texts that are put one after the other."""
    lengths = [item.length or 1 for item in texts]
    return text_type(
        MAX if MAX in lengths else sum(lengths),
        unicode=any(item.is_unicode for item in texts),
        fixed=all(item.name in ("char", "nchar") for item in texts),
    )


def merged(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    """Return what `UNION` or `VALUES` gives for one column. `NULL` has no type of its own."""
    given = [(node, value) for node, value in zip(nodes, values, strict=True) if not is_null(node)]
    types = [value.type for _, value in given if value.type is not None]
    if len(types) != len(given):
        return UNKNOWN
    if any(item.name == "decimal" for item in types):
        types = [
            decimal_operand(node, item, item) or item
            for (node, _), item in zip(given, types, strict=True)
        ]
    best = common_type(types)
    nullable = len(given) < len(nodes) or any(value.nullable for _, value in given)
    return Value(best, nullable or any(best and can_fail(item, best) for item in types))


def branches(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    """Return what `CASE`, `IIF` or `COALESCE` gives."""
    found = merged(nodes, values)
    numbers = [node.name for node in nodes if is_number(node)]
    # SQL Server calls `CASE ... THEN 1 ELSE 2.5 END` nullable.
    if len(numbers) == len(nodes) and len({"." in number for number in numbers}) > 1:
        return Value(found.type)
    return found


def varying(value: SqlType | None) -> SqlType | None:
    """Return a text type with a variable length."""
    if value is None or not value.is_text:
        return None
    return text_type(value.length or 1, unicode=value.is_unicode)


def widest(value: SqlType | None) -> SqlType | None:
    """Return the widest text type, which `REPLACE` and `STRING_AGG` give."""
    if value is None or not value.is_text:
        return None
    return text_type(MAX if value.length == MAX else 8000, unicode=value.is_unicode)


def call(name: str, nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value | None:
    """Return the result of a built-in function, or None when there is no such function."""
    name = name.lower()
    if name in FIXED:
        return FIXED[name]
    handler = _HANDLERS.get(name)
    if handler is None:
        return None
    return handler(nodes, values) if nodes else UNKNOWN


def _number(nodes: Sequence[exp.Expr], position: int) -> int | None:
    node = nodes[position] if len(nodes) > position else None
    return int(node.name) if node is not None and is_number(node) and node.name.isdigit() else None


def _isnull(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    if len(values) < 2 or is_null(nodes[0]):
        return values[-1]
    return Value(values[0].type, values[0].nullable and values[1].nullable)


def _coalesce(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    given = [pair for pair in zip(nodes, values, strict=True) if not is_null(pair[0])]
    return branches([node for node, _ in given], [value for _, value in given])


def _iif(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return branches(nodes[1:], values[1:])


def _choose(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return Value(branches(nodes[1:], values[1:]).type)


def _first(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return Value(values[0].type)


def _keep(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return values[0]


def _varying(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return Value(varying(values[0].type))


def _widest(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    return Value(widest(values[0].type))


def _total(*, average: bool) -> Handler:
    def rule(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
        value = values[0].type
        if value is None:
            return UNKNOWN
        if value.name == "decimal":
            scale = value.scale or 0
            return Value(decimal(38, max(scale, 6) if average else scale))
        if value.name in MONEY:
            return Value(SqlType("money"))
        if value.name in ("float", "real"):
            return Value(FLOAT)
        if value.name not in INTEGERS:
            return UNKNOWN
        return Value(BIGINT if value.name == "bigint" else INT)

    return rule


def _cut(position: int) -> Handler:
    """Return the rule of `LEFT`, `RIGHT` and `SUBSTRING`, whose length is at a position."""

    def rule(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
        whole, size = varying(values[0].type), _number(nodes, position)
        if whole is None or size is None or whole.length == MAX:
            return Value(whole)
        return Value(text_type(min(size, whole.length or 1), unicode=whole.is_unicode))

    return rule


def _length(position: int) -> Handler:
    def rule(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
        value = values[position].type if len(values) > position else None
        return Value(None if value is None else BIGINT if value.length == MAX else INT)

    return rule


def _concat(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    texts: list[SqlType] = []
    for node, (value, _) in zip(nodes, values, strict=True):
        if is_null(node):
            continue
        if value is None or not (value.is_text or value.name in CONCAT_LENGTHS):
            return Value(None, False)
        texts.append(value if value.is_text else text_type(CONCAT_LENGTHS[value.name]))
    whole = joined(texts) if texts else text_type(1)
    return Value(varying(whole), False)


def _concat_ws(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    joints = [item for node in nodes[2:] for item in (nodes[0], node)]
    pairs = dict(zip(map(id, nodes), values, strict=True))
    parts = [*nodes[1:2], *joints]
    return _concat(parts, [pairs[id(node)] for node in parts])


def _stuff(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    whole, cut = varying(values[0].type), _number(nodes, 2)
    added = values[3].type if len(values) > 3 else None
    if whole is None or added is None or cut is None or not added.is_text:
        return UNKNOWN
    if MAX in (whole.length, added.length):
        return Value(text_type(MAX, unicode=whole.is_unicode or added.is_unicode))
    size = max(0, (whole.length or 1) - cut) + (added.length or 1)
    return Value(text_type(size, unicode=whole.is_unicode or added.is_unicode))


def _space(nodes: Sequence[exp.Expr], _: Sequence[Value]) -> Value:
    return Value(text_type(_number(nodes, 0) or 8000))


def _replicate(nodes: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    whole, count = varying(values[0].type), _number(nodes, 1)
    if whole is None or whole.length == MAX:
        return Value(whole)
    if count is None:
        return UNKNOWN
    return Value(text_type((whole.length or 1) * count, unicode=whole.is_unicode))


def _str(nodes: Sequence[exp.Expr], _: Sequence[Value]) -> Value:
    size = _number(nodes, 1) if len(nodes) > 1 else 10
    return Value(None if size is None else text_type(size))


def _dateadd(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    value = values[-1].type
    if value is None:
        return UNKNOWN
    return Value(value if value.name in DATES else DATETIME)


def _parts(kind: SqlType) -> Handler:
    def rule(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
        return Value(kind, any(value.nullable for value in values))

    return rule


def _whole(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    value, nullable = values[0]
    if value is not None and value.name == "decimal":
        value = decimal(value.precision or 18, 0)
    return Value(value, nullable)


def _abs(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    value = values[0].type
    return Value(INT if value is not None and value.name in ("smallint", "tinyint") else value)


def _power(_: Sequence[exp.Expr], values: Sequence[Value]) -> Value:
    value = values[0].type
    if value is not None and value.name == "decimal":
        value = decimal(38, value.scale or 0)
    return Value(value)


_HANDLERS: dict[str, Handler] = {
    **dict.fromkeys(
        ("first_value", "lag", "last_value", "lead", "max", "min", "nullif", "switchoffset"), _first
    ),
    **dict.fromkeys(("lower", "ltrim", "reverse", "rtrim", "upper"), _varying),
    **dict.fromkeys(("round", "sign"), _keep),
    **dict.fromkeys(("ceiling", "floor"), _whole),
    "abs": _abs,
    "avg": _total(average=True),
    "charindex": _length(1),
    "choose": _choose,
    "coalesce": _coalesce,
    "concat": _concat,
    "concat_ws": _concat_ws,
    "dateadd": _dateadd,
    "datefromparts": _parts(SqlType("date")),
    "datetimefromparts": _parts(DATETIME),
    "iif": _iif,
    "isnull": _isnull,
    "left": _cut(1),
    "len": _length(0),
    "power": _power,
    "replace": _widest,
    "replicate": _replicate,
    "right": _cut(1),
    "space": _space,
    "str": _str,
    "stuff": _stuff,
    "substring": _cut(2),
    "sum": _total(average=False),
}
