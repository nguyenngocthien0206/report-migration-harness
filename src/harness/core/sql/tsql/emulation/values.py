"""T-SQL types as Python values, reference engine types, logical types and literals.

The oracle keeps the types of the bundle's result set (SPEC 5.4), so live, emulated and snapshot
answers compare value by value (Q-077).
"""

from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlglot import exp

from harness.core.sql.tsql.parser import Legacy
from harness.core.sql.tsql.types import INTEGERS, MONEY, TEXTS, SqlType, read_type
from harness.errors import ConfigError

DATETIMES = ("datetime", "datetime2", "smalldatetime")
# Reference engine (DuckDB, D-024) type of each T-SQL type that has no size to carry over.
ENGINE = {
    "bigint": "BIGINT",
    "int": "INTEGER",
    "smallint": "SMALLINT",
    "tinyint": "SMALLINT",
    "bit": "BOOLEAN",
    "float": "DOUBLE",
    "real": "FLOAT",
    "money": "DECIMAL(19,4)",
    "smallmoney": "DECIMAL(10,4)",
    "date": "DATE",
    "datetime": "TIMESTAMP",
    "datetime2": "TIMESTAMP",
    "smalldatetime": "TIMESTAMP",
    "datetimeoffset": "TIMESTAMPTZ",
    "time": "TIME",
    "uniqueidentifier": "VARCHAR",
}
LOGICAL = {
    **dict.fromkeys(INTEGERS, "integer"),
    **dict.fromkeys(("decimal", "float", "real", *MONEY), "number"),
    **dict.fromkeys(TEXTS, "string"),
    **dict.fromkeys(DATETIMES, "timestamp"),
    "bit": "boolean",
    "date": "date",
}


def sql_type(text: str) -> SqlType:
    """Read a type of the bundle, or explain that the oracle does not know it."""
    found = read_type(text)
    if found is None or (found.name not in ENGINE and found.name not in (*TEXTS, "decimal")):
        raise ConfigError(f"The legacy type `{text}` is not known to the oracle.")
    return found


def engine_type(kind: SqlType) -> str:
    """Return the reference engine type that holds values of a T-SQL type."""
    if kind.name == "decimal":
        return f"DECIMAL({kind.precision},{kind.scale or 0})"
    return "VARCHAR" if kind.is_text else ENGINE[kind.name]


def logical_type(kind: SqlType) -> str:
    """Return the ODCS logical type of a T-SQL type, for canonical SQL (SPEC 7.1)."""
    return LOGICAL.get(kind.name, "string")


def python_value(raw: Any, kind: SqlType) -> Any:
    """Return a value of a result as the Python value of its T-SQL type. NULL stays None."""
    if raw is None:
        return None
    try:
        return _convert(raw, kind)
    except (ArithmeticError, InvalidOperation, TypeError, ValueError) as error:
        raise ConfigError(f"`{raw!r}` is no value of the legacy type `{kind}`.") from error


def _convert(raw: Any, kind: SqlType) -> Any:
    name = kind.name
    if name == "decimal" or name in MONEY:
        scale = kind.scale if name == "decimal" else 4
        number = raw if isinstance(raw, Decimal) else Decimal(str(raw))
        return number.quantize(Decimal(1).scaleb(-(scale or 0)), ROUND_HALF_UP)
    if name in INTEGERS:
        number = Decimal(str(int(raw) if isinstance(raw, bool) else raw))
        if number != number.to_integral_value():
            raise ValueError(raw)
        return int(number)
    if name == "bit":
        return _bit(raw)
    if name in ("float", "real"):
        return float(raw)
    if name == "date":
        return _date(raw)
    if name in DATETIMES:
        return _datetime(raw)
    if name == "time":
        return raw if isinstance(raw, dt.time) else dt.time.fromisoformat(str(raw))
    return str(raw)


def _bit(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("1", "true"):
        return True
    if text in ("0", "false"):
        return False
    raise ValueError(raw)


def _date(raw: Any) -> dt.date:
    if isinstance(raw, dt.datetime):
        return raw.date()
    if isinstance(raw, dt.date):
        return raw
    return dt.date.fromisoformat(str(raw).strip()[:10])


def _datetime(raw: Any) -> dt.datetime:
    if isinstance(raw, dt.datetime):
        return raw
    if isinstance(raw, dt.date):
        return dt.datetime.combine(raw, dt.time())
    return dt.datetime.fromisoformat(str(raw).strip())


def parameter_value(value: Any, kind: SqlType, name: str) -> Any:
    """Return a case parameter (a JSON value of `legacy_params`) as a value of its type."""
    if value is None:
        return None
    wrong = ConfigError(f"`legacy_params.{name}` = {value!r} is no value of type `{kind}`.")
    if kind.name == "bit":
        if isinstance(value, str) or value not in (0, 1):
            raise wrong
        return bool(value)
    if kind.name in INTEGERS and (isinstance(value, bool) or not isinstance(value, int | str)):
        raise wrong
    if kind.is_text:
        if not isinstance(value, str):
            raise wrong
        return value
    if kind.name in ("date", *DATETIMES) and not isinstance(value, str | dt.date):
        raise wrong
    try:
        return _convert(value, kind)
    except (ArithmeticError, InvalidOperation, TypeError, ValueError) as error:
        raise wrong from error


def literal(value: Any, kind: SqlType) -> exp.Expr:
    """Return a T-SQL literal of a parameter, typed so that the emulation sees its type."""
    if value is None:
        return exp.Cast(this=exp.Null(), to=_data_type(kind))
    if kind.name == "bit":
        return exp.Literal.number(1 if value else 0)
    if kind.name in INTEGERS:
        return exp.Literal.number(int(value))
    if isinstance(value, dt.datetime):
        text = value.isoformat(sep=" ")
    elif isinstance(value, dt.date | Decimal):
        text = str(value)
    else:
        text = str(value)
    string: exp.Expr = exp.National(this=text) if kind.is_unicode else exp.Literal.string(text)
    return exp.Cast(this=string, to=_data_type(kind))


def _data_type(kind: SqlType) -> exp.DataType:
    return exp.DataType.build(str(kind), dialect=Legacy)
