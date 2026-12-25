"""Canonical functions as standard sqlglot expressions, which the transpiler writes per dialect.

Functions that sqlglot already knows keep their node. The others are built here. A platform
whose translation is wrong overrides it in `platforms/<name>/functions.yaml` (SPEC 7.2).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlglot import exp

from harness.errors import CheckFailedError

type Builder = Callable[[Sequence[exp.Expr]], exp.Expr]

UTC = "UTC"
UNITS = ("day", "week", "month", "quarter", "year")  # calendar units of the date functions
ELAPSED_UNITS = ("second", "minute", "hour", "day")  # units of a fixed length
# Inner steps that platforms may override; canonical SQL cannot call them.
SHA256_HEX = "sha256_hex"  # of `surrogate_key`
MONDAY_OF = "monday_of"  # of `date_trunc('week', x)` and `date_trunc_week`
ADD_ELAPSED = {unit: f"add_{unit}s" for unit in ELAPSED_UNITS}  # of `timestamp_add`


def name_of(node: exp.Func) -> str:
    """Return the canonical name of a function node."""
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return node.sql_name().lower()


def _text(node: exp.Expr, what: str) -> str:
    if isinstance(node, exp.Literal) and node.is_string:
        return str(node.this).lower()
    raise CheckFailedError(f"The {what} must be a quoted word, such as 'month'.")


def _unit(node: exp.Expr, units: Sequence[str] = UNITS) -> exp.Var:
    unit = _text(node, "unit")
    if unit not in units:
        raise CheckFailedError(f"Unit '{unit}' is not one of {', '.join(units)}.")
    return exp.var(unit.upper())


def _date(node: exp.Expr) -> exp.Expr:
    return exp.cast(node, exp.DataType.build("date"))


def _arity(name: str, args: Sequence[exp.Expr], *counts: int) -> None:
    if len(args) not in counts:
        expected = " or ".join(str(count) for count in counts)
        raise CheckFailedError(f"`{name}` takes {expected} arguments, not {len(args)}.")


def _format_year_month(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("format_year_month", args, 1)
    return exp.TimeToStr(this=args[0], format=exp.Literal.string("%Y-%m"))


def _hour_start(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("hour_start", args, 1)
    # Keeps the timestamp; `date_trunc` returns a date. The cast gives a bare null its type.
    value = exp.cast(args[0], exp.DataType.build("timestamp"))
    return exp.TimestampTrunc(this=value, unit=exp.var("HOUR"))


def _to_local(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("to_local", args, 2)
    source = exp.Literal.string(UTC)
    return exp.ConvertTimezone(source_tz=source, target_tz=args[1], timestamp=args[0])


def _to_utc(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("to_utc", args, 2)
    target = exp.Literal.string(UTC)
    return exp.ConvertTimezone(source_tz=args[1], target_tz=target, timestamp=args[0])


def _safe_divide(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("safe_divide", args, 2)
    return exp.SafeDivide(this=args[0], expression=args[1])


def _week_of_year(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("week_of_year", args, 1)
    return exp.WeekOfYear(this=_date(args[0]))


def _date_add(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("date_add", args, 3)
    return _date(exp.DateAdd(this=_date(args[2]), expression=args[1], unit=_unit(args[0])))


def _timestamp_add(args: Sequence[exp.Expr]) -> exp.Expr:
    """Add exact elapsed time. Each unit is a step of its own, which platforms spell differently."""
    _arity("timestamp_add", args, 3)
    unit = _unit(args[0], ELAPSED_UNITS).name.lower()
    # The cast gives a bare null its type.
    value = exp.cast(args[2], exp.DataType.build("timestamp"))
    return exp.Anonymous(this=ADD_ELAPSED[unit], expressions=[value, args[1]])


def _add_elapsed(unit: str) -> Builder:
    def build(args: Sequence[exp.Expr]) -> exp.Expr:
        _arity(ADD_ELAPSED[unit], args, 2)
        return exp.TimestampAdd(this=args[0], expression=args[1], unit=exp.var(unit.upper()))

    return build


def _part(name: str, date: exp.Expr) -> exp.Expr:
    # EXTRACT, which every dialect writes (T-SQL has no QUARTER() function).
    return exp.Extract(this=exp.var(name), expression=date.copy())


def _date_diff(args: Sequence[exp.Expr]) -> exp.Expr:
    """Count calendar boundaries crossed. Databricks counts whole units, so it is spelled out."""
    _arity("date_diff", args, 3)
    unit = _unit(args[0]).name.lower()
    start, end = _date(args[1]), _date(args[2])
    if unit == "week":
        raise CheckFailedError("`date_diff` counts day, month, quarter or year; weeks differ.")
    if unit == "day":
        return exp.DateDiff(this=end, expression=start, unit=exp.var("DAY"))
    years = exp.Sub(this=_part("YEAR", end), expression=_part("YEAR", start))
    if unit == "year":
        return exp.Paren(this=years)
    part, size = ("MONTH", 12) if unit == "month" else ("QUARTER", 4)
    scaled = exp.Mul(this=exp.Paren(this=years), expression=exp.Literal.number(size))
    inner = exp.Sub(this=_part(part, end), expression=_part(part, start))
    return exp.Paren(this=exp.Add(this=scaled, expression=exp.Paren(this=inner)))


def _trunc(this: exp.Expr, unit: str) -> exp.Expr:
    """Build `date_trunc`; its constructor has no type hints."""
    trunc = exp.DateTrunc
    # Periods of a day or more depend on the date only.
    if unit == "WEEK":
        return exp.Anonymous(this=MONDAY_OF, expressions=[_date(this)])
    node: exp.Expr = trunc(this=_date(this), unit=exp.Literal.string(unit))  # type: ignore[no-untyped-call]
    return _date(node)


def _monday_of(args: Sequence[exp.Expr]) -> exp.Expr:
    """A canonical week starts on Monday (ISO 8601); a bare WEEK depends on the platform."""
    _arity(MONDAY_OF, args, 1)
    trunc = exp.DateTrunc
    monday = exp.WeekStart(this=exp.var("MONDAY"))
    node: exp.Expr = trunc(this=args[0], unit=monday)  # type: ignore[no-untyped-call]
    return _date(node)


def _date_trunc(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("date_trunc", args, 2)
    unit = _unit(args[0]).name
    # A day is the date itself; Databricks `trunc` has no DAY.
    return _date(args[1]) if unit == "DAY" else _trunc(args[1], unit)


def _date_trunc_week(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity("date_trunc_week", args, 2)
    start = _text(args[1], "first day of the week")
    if start == "monday":
        return _trunc(args[0], "WEEK")
    if start != "sunday":
        raise CheckFailedError("`date_trunc_week` takes 'monday' or 'sunday'.")
    one, day = exp.Literal.number(1), exp.var("DAY")
    shifted = exp.DateAdd(this=_date(args[0]), expression=one, unit=day)
    monday = _trunc(shifted, "WEEK")
    back = exp.DateAdd(this=monday, expression=exp.Literal.number(-1), unit=day.copy())
    return _date(back)


def _surrogate_key(args: Sequence[exp.Expr]) -> exp.Expr:
    if not args:
        raise CheckFailedError("`surrogate_key` takes at least one argument.")
    parts = [
        exp.Coalesce(
            this=exp.cast(arg, exp.DataType.build("text")),
            expressions=[exp.Literal.string("\\N")],
        )
        for arg in args
    ]
    # No part is null, so a plain concatenation is portable (BigQuery has no CONCAT_WS).
    pieces: list[exp.Expr] = []
    for part in parts:
        pieces.extend([exp.Literal.string("|"), part] if pieces else [part])
    joined = exp.Concat(expressions=pieces, safe=True, coalesce=False)
    # Kept as a call: platforms whose SHA-256 returns bytes override `sha256_hex`.
    return exp.Anonymous(this=SHA256_HEX, expressions=[joined])


def _sha256_hex(args: Sequence[exp.Expr]) -> exp.Expr:
    _arity(SHA256_HEX, args, 1)
    return exp.SHA2(this=args[0], length=exp.Literal.number(256))


BUILDERS: dict[str, Builder] = {
    "date_add": _date_add,
    "date_diff": _date_diff,
    "date_trunc": _date_trunc,
    "date_trunc_week": _date_trunc_week,
    "format_year_month": _format_year_month,
    "hour_start": _hour_start,
    "safe_divide": _safe_divide,
    SHA256_HEX: _sha256_hex,
    MONDAY_OF: _monday_of,
    "surrogate_key": _surrogate_key,
    "timestamp_add": _timestamp_add,
    "to_local": _to_local,
    "to_utc": _to_utc,
    "week_of_year": _week_of_year,
    **{step: _add_elapsed(unit) for unit, step in ADD_ELAPSED.items()},
}
