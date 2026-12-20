"""Physical types of a source, read into what landing needs to know about them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from harness.core.artifacts.platform import Typemap

type ColumnKind = Literal["string", "integer", "number", "boolean", "date", "timestamp", "time"]

# Type names of SQL Server, PostgreSQL, Oracle, MySQL and DuckDB. Whole numbers give their bits.
KINDS: dict[str, tuple[ColumnKind, int | None]] = {
    **dict.fromkeys(
        ("char", "varchar", "nchar", "nvarchar", "varchar2", "nvarchar2", "character"),
        ("string", None),
    ),
    **dict.fromkeys(("character varying", "text", "ntext", "clob", "string"), ("string", None)),
    **dict.fromkeys(("uniqueidentifier", "uuid", "xml", "json", "jsonb"), ("string", None)),
    "tinyint": ("integer", 8),
    **dict.fromkeys(("smallint", "int2"), ("integer", 16)),
    **dict.fromkeys(("int", "integer", "int4", "mediumint"), ("integer", 32)),
    **dict.fromkeys(("bigint", "int8"), ("integer", 64)),
    **dict.fromkeys(("decimal", "numeric", "number", "dec"), ("number", None)),
    **dict.fromkeys(("float", "real", "double", "double precision"), ("number", None)),
    **dict.fromkeys(("money", "smallmoney"), ("number", None)),
    **dict.fromkeys(("bit", "boolean", "bool"), ("boolean", None)),
    "date": ("date", None),
    **dict.fromkeys(("datetime", "datetime2", "smalldatetime", "timestamp"), ("timestamp", None)),
    **dict.fromkeys(
        ("datetimeoffset", "timestamptz", "timestamp with time zone", "timestamp with timezone"),
        ("timestamp", None),
    ),
    "timestamp without time zone": ("timestamp", None),
    **dict.fromkeys(("time", "time without time zone"), ("time", None)),
}
ZONED = ("datetimeoffset", "timestamptz", "timestamp with time zone", "timestamp with timezone")
FIXED = {"money": (19, 4), "smallmoney": (10, 4)}
TYPE = re.compile(r"^([a-z_][a-z0-9_ ]*?)\s*(?:\(\s*([0-9a-z]+)\s*(?:,\s*(\d+)\s*)?\))?( .*)?$")


@dataclass(frozen=True, slots=True)
class SourceType:
    """A type of a source column. None means that the source does not say."""

    kind: ColumnKind
    precision: int | None = None
    scale: int | None = None
    bits: int | None = None
    length: int | None = None
    zoned: bool | None = None


def parse_type(text: str) -> SourceType | None:
    """Read a physical type such as `decimal(18,2)`. None: the harness does not load this type."""
    plain = re.sub(r"\s+collate\s.*$", "", " ".join(text.lower().split()))
    match = TYPE.match(plain)
    if match is None:
        return None
    # `timestamp(6) with time zone` has its size in the middle.
    name, first, second = f"{match[1]}{match[4] or ''}".strip(), match[2], match[3]
    if name not in KINDS:
        return None
    kind, bits = KINDS[name]
    size = int(first) if first and first.isdigit() else None
    if kind == "number":
        precision, scale = FIXED.get(name, (None, None))
        if name in ("decimal", "numeric", "number", "dec") and size is not None:
            precision, scale = size, int(second or 0)
        return SourceType(kind, precision, scale)
    if kind == "timestamp":
        return SourceType(kind, zoned=name in ZONED)
    return SourceType(kind, bits=bits, length=size if kind == "string" else None)


def is_float(text: str) -> bool:
    """Tell whether a physical type only holds approximate numbers."""
    return text.lower().partition("(")[0].strip() in ("float", "real", "double", "double precision")


def difference(old: SourceType, new: SourceType) -> bool:
    """Tell whether two types differ in something that both of them say."""
    pairs = (
        (old.precision, new.precision),
        (old.scale, new.scale),
        (old.bits, new.bits),
        (old.length, new.length),
        (old.zoned, new.zoned),
    )
    return old.kind != new.kind or any(a != b for a, b in pairs if None not in (a, b))


def holds(kind: ColumnKind, precision: int | None, scale: int | None, new: SourceType) -> bool:
    """Tell whether a landing column can hold every value of a new source type."""
    if kind == "number" and new.kind == "integer":
        # 19 digits hold every bigint, 10 every int, 5 every smallint.
        digits = {8: 3, 16: 5, 32: 10}.get(new.bits or 64, 19)
        return (precision or 38) - (scale or 0) >= digits
    if kind != new.kind:
        return False
    if kind != "number" or None in (precision, scale, new.precision, new.scale):
        return kind != "number"
    whole = (new.precision or 0) - (new.scale or 0)
    return (precision or 0) - (scale or 0) >= whole and (scale or 0) >= (new.scale or 0)


def physical_type(
    typemap: Typemap, kind: ColumnKind, precision: int | None, scale: int | None
) -> tuple[str, int | None, int | None]:
    """Return the type of a landing column on a platform, with its precision and scale."""
    rule = typemap.types[kind]
    if "{precision}" not in rule.render:
        return rule.render, None, None
    if precision is None and rule.default is not None:
        precision, scale = rule.default.precision, rule.default.scale
    precision, scale = precision or 38, scale or 0
    return rule.render.format(precision=precision, scale=scale), precision, scale
