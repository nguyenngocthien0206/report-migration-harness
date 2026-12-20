"""Types of T-SQL values. The rules were checked on SQL Server 2019 (docs/REFERENCES.md)."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from sqlglot import exp

from harness.core.sql.tsql.parser import Legacy

MAX = -1  # the length of `varchar(max)`
MAX_PRECISION = 38
SPELLINGS = {"integer": "int", "numeric": "decimal", "timestamp": "rowversion"}
# Highest first: a mixed expression takes the type of the higher operand.
PRECEDENCE = (
    "sql_variant", "xml", "datetimeoffset", "datetime2", "datetime", "smalldatetime", "date",
    "time", "float", "real", "decimal", "money", "smallmoney", "bigint", "int", "smallint",
    "tinyint", "bit", "ntext", "text", "image", "rowversion", "uniqueidentifier", "nvarchar",
    "nchar", "varchar", "char", "varbinary", "binary",
)  # fmt: skip
INTEGERS = {"bigint": 19, "int": 10, "smallint": 5, "tinyint": 3}
MONEY = ("money", "smallmoney")
TEXTS = ("char", "varchar", "nchar", "nvarchar")
BINARIES = ("binary", "varbinary")
DATES = ("datetimeoffset", "datetime2", "datetime", "smalldatetime", "date", "time")
FRACTIONS = ("datetimeoffset", "datetime2", "time")
_TYPE = re.compile(r"([a-z_0-9.]+)\s*(?:\(\s*(\w+)\s*(?:,\s*(\d+)\s*)?\))?")


@dataclass(frozen=True, slots=True)
class SqlType:
    """A type with its sizes. `length` is for texts, `scale` also for fractions of seconds."""

    name: str
    length: int | None = None
    precision: int | None = None
    scale: int | None = None

    @property
    def is_text(self) -> bool:
        """Tell whether this is a text type."""
        return self.name in TEXTS

    @property
    def is_unicode(self) -> bool:
        """Tell whether this is `nchar` or `nvarchar`."""
        return self.name in ("nchar", "nvarchar")

    def __str__(self) -> str:
        """Write the type as T-SQL does, in lower case."""
        if self.length is not None:
            return f"{self.name}({'max' if self.length == MAX else self.length})"
        if self.precision is not None:
            return f"{self.name}({self.precision},{self.scale or 0})"
        return self.name if self.scale is None else f"{self.name}({self.scale})"


INT, BIGINT, FLOAT = SqlType("int"), SqlType("bigint"), SqlType("float")


def decimal(precision: int, scale: int) -> SqlType:
    """Return a decimal type."""
    return SqlType("decimal", precision=precision, scale=scale)


def text_type(length: int, *, unicode: bool = False, fixed: bool = False) -> SqlType:
    """Return a text type. The length stays inside the limit, unless it is `max`."""
    limit = 4000 if unicode else 8000
    size = MAX if length == MAX else max(1, min(length, limit))
    return SqlType(("n" if unicode else "") + ("char" if fixed else "varchar"), length=size)


def read_type(text: str, *, cast: bool = False) -> SqlType | None:
    """Read a type as it is written. A text without a length has 30 in a cast and 1 elsewhere."""
    match = _TYPE.fullmatch(text.strip().lower().replace("[", "").replace("]", ""))
    if match is None:
        return None
    name, first, second = match[1].removeprefix("sys."), match[2], match[3]
    name = SPELLINGS.get(name, name)
    size = int(first) if first and first.isdigit() else None
    if name == "sysname":
        return text_type(128, unicode=True)
    if name in TEXTS or name in BINARIES:
        return SqlType(name, length=MAX if first == "max" else size or (30 if cast else 1))
    if name == "decimal":
        return decimal(size or 18, int(second or 0))
    if name == "float":
        return SqlType("real" if size is not None and size <= 24 else "float")
    if name in FRACTIONS:
        return SqlType(name, scale=7 if size is None else size)
    return SqlType(name) if name in PRECEDENCE or first is None else None


def type_of_node(node: exp.Expr | None, *, cast: bool = False) -> SqlType | None:
    """Return the type that a `CAST` or a column definition names."""
    if not isinstance(node, exp.DataType):
        return None
    found = read_type(node.sql(dialect=Legacy), cast=cast)
    # A name that SQL Server does not define is an alias type, whose base is not in the script.
    return found if found and found.name in PRECEDENCE else None


def as_decimal(value: SqlType) -> SqlType | None:
    """Return the decimal that holds a number, or None for another type."""
    if value.name == "decimal":
        return value
    if value.name in INTEGERS:
        return decimal(INTEGERS[value.name], 0)
    if value.name in MONEY:
        return decimal(19 if value.name == "money" else 10, 4)
    return None


def can_fail(value: SqlType, target: SqlType) -> bool:
    """Tell whether a silent conversion can fail or lose digits, which makes a result nullable."""
    if value.name == target.name:
        return False
    if value.is_text or value.name in BINARIES:
        return not (target.is_text or target.name in BINARIES)
    if target.name == "float":
        return value.name in ("bigint", "decimal", *MONEY)
    if target.name == "real":
        return value.name in ("bigint", "int", "decimal", *MONEY)
    if target.name in DATES:
        return (value.name, target.name) != ("date", "datetime2")
    return False


def _fit(whole: int, scale: int, kept: int) -> SqlType:
    """Cut the scale when the precision is over 38, so that the whole part stays."""
    if whole + scale <= MAX_PRECISION:
        return decimal(whole + scale, scale)
    return decimal(MAX_PRECISION, min(scale, max(MAX_PRECISION - whole, kept)))


def decimal_result(operator: type[exp.Expr], left: SqlType, right: SqlType) -> SqlType:
    """Return the type of `left operator right` for two decimals."""
    p1, s1, p2, s2 = left.precision or 0, left.scale or 0, right.precision or 0, right.scale or 0
    if operator is exp.Mul:
        return _fit(p1 + p2 + 1 - s1 - s2, s1 + s2, min(s1 + s2, 6))
    if operator is exp.Div:
        scale = max(6, s1 + p2 + 1)
        return _fit(p1 - s1 + s2, scale, 6)
    scale = max(s1, s2)
    if operator is exp.Mod:
        return decimal(min(p1 - s1, p2 - s2) + scale, scale)
    whole = max(p1 - s1, p2 - s2)
    if whole + scale + 1 <= MAX_PRECISION:
        return decimal(whole + scale + 1, scale)
    return decimal(MAX_PRECISION, min(scale, MAX_PRECISION - whole))


def common_type(types: list[SqlType]) -> SqlType | None:
    """Return the type that `CASE`, `COALESCE` or `UNION` gives to values of several types."""
    if not types or any(item.name not in PRECEDENCE for item in types):
        return None
    best = min(types, key=lambda item: PRECEDENCE.index(item.name))
    if best.name == "decimal":
        numbers = [number for item in types if (number := as_decimal(item))]
        if len(numbers) != len(types):
            return best
        scale = max(item.scale or 0 for item in numbers)
        whole = max((item.precision or 0) - (item.scale or 0) for item in numbers)
        return _fit(whole, scale, 0)
    if best.is_text or best.name in BINARIES:
        same = [item for item in types if item.is_text or item.name in BINARIES]
        lengths = [item.length or 1 for item in same]
        return replace(best, length=MAX if MAX in lengths else max(lengths))
    if best.name in FRACTIONS:
        scales = [3 if i.name == "datetime" else i.scale or 0 for i in types]
        return replace(best, scale=max(scales))
    return best
