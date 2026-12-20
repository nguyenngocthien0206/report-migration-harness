"""Type and nullability of T-SQL expressions, as `sp_describe_first_result_set` reports them.

SQL Server calls most computed values nullable, also `CAST` and `COUNT`. Every rule here was
checked on SQL Server 2019. What has no rule has no type: the harness does not guess.
"""

from __future__ import annotations

from typing import Protocol

from sqlglot import exp

from harness.core.sql.tsql.functions import (
    DATE_PARTS,
    DATETIME,
    UNKNOWN,
    Value,
    branches,
    call,
    decimal_operand,
    is_null,
    joined,
    varying,
    widest,
)
from harness.core.sql.tsql.types import (
    FLOAT,
    INT,
    INTEGERS,
    MONEY,
    PRECEDENCE,
    SqlType,
    can_fail,
    common_type,
    decimal,
    decimal_result,
    text_type,
    type_of_node,
)

SERVER_VARIABLES = {
    **dict.fromkeys(("error", "fetch_status", "rowcount", "trancount"), Value(INT, False)),
    "servername": Value(text_type(128, unicode=True)),
}
OPERATORS = (exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod)


class Names(Protocol):
    """What an expression may refer to."""

    def column(self, node: exp.Column) -> Value:
        """Return a column of the sources of the query."""
        ...

    def variable(self, name: str) -> Value:
        """Return a parameter or a local variable. The name comes without `@`."""
        ...

    def function(self, node: exp.Expr) -> Value:
        """Return the result of a function that is not built in."""
        ...

    def query(self, node: exp.Expr) -> Value:
        """Return the first column of a subquery."""
        ...


def infer(node: exp.Expr, names: Names) -> Value:
    """Return what SQL Server says about an expression."""
    if isinstance(node, exp.Alias | exp.Paren | exp.Collate | exp.Window):
        return infer(node.this, names)
    if isinstance(node, exp.Distinct) and len(node.expressions) == 1:  # SUM(DISTINCT x)
        return infer(node.expressions[0], names)
    if isinstance(node, exp.Literal | exp.National):
        return Value(_literal(node), False)
    if isinstance(node, exp.Column):
        return names.column(node)
    if isinstance(node, exp.Parameter):
        if isinstance(node.this, exp.Parameter):
            return SERVER_VARIABLES.get(node.this.name.lower(), UNKNOWN)
        return names.variable(node.name)
    if isinstance(node, exp.Convert):
        return Value(type_of_node(node.this, cast=True))
    if isinstance(node, exp.Cast):
        return Value(type_of_node(node.args["to"], cast=True))
    if isinstance(node, exp.Extract):  # DATEPART
        return Value(INT)
    if isinstance(node, exp.CurrentTimestamp):
        return Value(DATETIME, False)
    if isinstance(node, exp.Neg):
        value = infer(node.this, names)
        return value if isinstance(node.this.unnest(), exp.Literal) else Value(value.type)
    if isinstance(node, OPERATORS):
        return _arithmetic(node, infer(node.left, names), infer(node.right, names))
    if isinstance(node, exp.BitwiseNot):
        return infer(node.this, names)
    if isinstance(node, exp.BitwiseAnd | exp.BitwiseOr | exp.BitwiseXor):
        one, two = infer(node.left, names), infer(node.right, names)
        kinds = [item.type for item in (one, two) if item.type is not None]
        whole = len(kinds) == 2 and all(item.name in (*INTEGERS, "bit") for item in kinds)
        return Value(common_type(kinds) if whole else None, one.nullable or two.nullable)
    if isinstance(node, exp.Case):
        nodes = [item.args["true"] for item in node.args["ifs"]]
        nodes.append(node.args.get("default") or exp.Null())
        return branches(nodes, [infer(item, names) for item in nodes])
    if isinstance(node, exp.Subquery | exp.Select | exp.SetOperation):
        return Value(names.query(node).type)
    if isinstance(node, exp.Trim):
        return Value(varying(infer(node.this, names).type))
    if isinstance(node, exp.GroupConcat):
        return Value(widest(infer(node.this, names).type))
    if isinstance(node, exp.AtTimeZone):
        value = infer(node.this, names)
        scale = value.type.scale if value.type else None
        return Value(SqlType("datetimeoffset", scale=7 if scale is None else scale))
    if isinstance(node, exp.Anonymous):
        nodes = node.expressions
        skip = 1 if node.name.lower() in DATE_PARTS else 0  # `day` is no column
        values = [UNKNOWN] * skip + [infer(item, names) for item in nodes[skip:]]
        found = call(node.name, nodes, values)
        return names.function(node) if found is None else found
    return names.function(node) if isinstance(node, exp.Dot) else UNKNOWN


def _literal(node: exp.Literal | exp.National) -> SqlType | None:
    text = node.name
    if isinstance(node, exp.National):
        return text_type(len(text), unicode=True)
    if node.is_string:
        return text_type(len(text))
    if "e" in text.lower():
        return FLOAT
    whole, point, fraction = text.partition(".")
    digits = len(whole.lstrip("0"))
    if point:
        return decimal(max(1, digits + len(fraction)), len(fraction))
    return INT if int(text) < 2**31 else decimal(digits, 0)


def _arithmetic(node: exp.Binary, left: Value, right: Value) -> Value:
    either = left.nullable or right.nullable
    one, two = left.type, right.type
    if isinstance(node, exp.Add):
        # `x + NULL` takes the type of `x`.
        if two is None and is_null(node.right) and one is not None and one.is_text:
            two = text_type(1)
        elif one is None and is_null(node.left) and two is not None and two.is_text:
            one = text_type(1)
    if one is None or two is None or {one.name, two.name} - set(PRECEDENCE):
        return UNKNOWN
    if one.is_text and two.is_text:
        return Value(joined([one, two]), either) if isinstance(node, exp.Add) else UNKNOWN
    best = min(one, two, key=lambda item: PRECEDENCE.index(item.name))
    if best.name == "decimal":
        first, second = decimal_operand(node.left, one, two), decimal_operand(node.right, two, one)
        if first is None or second is None:
            return UNKNOWN
        return Value(decimal_result(type(node), first, second))
    if best.name in ("float", "real"):
        return Value(best, either or can_fail(one, best) or can_fail(two, best))
    if best.name in (*INTEGERS, *MONEY, "datetime", "smalldatetime"):
        return Value(best)
    return UNKNOWN
