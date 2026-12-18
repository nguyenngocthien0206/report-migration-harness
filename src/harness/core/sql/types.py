"""Casts to ODCS logical types, written with the physical types of a platform (SPEC 7.1, 8)."""

from __future__ import annotations

from sqlglot import exp
from sqlglot.errors import ParseError

from harness.core.artifacts.platform import Typemap
from harness.errors import ConfigError

T = exp.DataType.Type
# How the canonical parser reads each logical type name, and the casts the harness builds.
LOGICAL = {
    T.TEXT: "string",
    T.VARCHAR: "string",
    T.INT: "integer",
    T.BIGINT: "integer",
    T.DECIMAL: "number",
    T.BOOLEAN: "boolean",
    T.DATE: "date",
    T.TIMESTAMP: "timestamp",
    T.TIMESTAMPNTZ: "timestamp",
}


def zone_free(tree: exp.Expr) -> exp.Expr:
    """A canonical timestamp has no zone (D-047); a bare TIMESTAMP has one on Databricks."""
    for kind in tree.find_all(exp.DataType):
        if kind.this == T.TIMESTAMP:
            kind.set("this", T.TIMESTAMPNTZ)
    return tree


def double_division(tree: exp.Expr) -> exp.Expr:
    """`/` divides doubles on every platform, as on the reference engine (catalog header)."""
    for node in list(tree.find_all(exp.Div, exp.SafeDivide)):
        dividend = node.this
        if not (isinstance(dividend, exp.Cast) and dividend.to.this == T.DOUBLE):
            node.set("this", exp.cast(dividend.copy(), exp.DataType.build("double")))
    return tree


def physical_types(tree: exp.Expr, typemap: Typemap, platform: str) -> exp.Expr:
    """Write every cast to a logical type with the `render` type of the platform's typemap."""
    for cast in list(tree.find_all(exp.Cast)):
        kind = cast.args.get("to")
        logical = LOGICAL.get(kind.this) if isinstance(kind, exp.DataType) else None
        if logical is None or not isinstance(kind, exp.DataType):
            continue
        cast.set("to", _physical(kind, logical, typemap, platform))
    return tree


def _physical(kind: exp.DataType, logical: str, typemap: Typemap, platform: str) -> exp.DataType:
    rule = typemap.types[logical]  # type: ignore[index]
    text = rule.render
    if "{precision}" in text or "{scale}" in text:
        sizes = [int(size.name) for size in kind.expressions if size.name.isdigit()]
        default = rule.default
        precision = sizes[0] if sizes else default.precision if default else 38
        scale = sizes[1] if len(sizes) > 1 else 0 if sizes else default.scale if default else 0
        text = text.format(precision=precision, scale=scale)
    try:
        return exp.DataType.build(text, dialect=platform)
    except (ParseError, ValueError) as error:
        raise ConfigError(f"Type `{text}` of the {platform} typemap is not valid SQL.") from error
