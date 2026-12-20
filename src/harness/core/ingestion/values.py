"""What a landed value is: the same for every ingestion binding (SPEC 5.5, D-047).

Only the standard library: the `dlt` binding copies this module into the pipeline it renders, so
that the pipeline runs without the harness. Messages name the column and never the value, because
the value can be personal data.
"""

from __future__ import annotations

import datetime as dt
import json
import struct
from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_EVEN, Context, Decimal, InvalidOperation
from typing import Any

# The largest precision of any platform is 76, so a value is never rounded by the arithmetic.
EXACT = Context(prec=100, rounding=ROUND_HALF_EVEN)
BOOLEANS = {"1": True, "true": True, "0": False, "false": False}


class ValueProblem(ValueError):
    """A value does not fit the landing column."""


def convert(value: Any, column: Mapping[str, Any]) -> Any:
    """Return a source value as landing keeps it, or raise ValueProblem."""
    if value is None:
        if not column["nullable"]:
            raise ValueProblem(f"column `{column['name']}` is empty but required")
        return None
    try:
        return CONVERTERS[column["kind"]](value, column)
    except (ValueError, InvalidOperation, OverflowError, TypeError) as error:
        reason = str(error) if isinstance(error, ValueProblem) else f"is no {column['kind']}"
        raise ValueProblem(f"column `{column['name']}` {reason}") from None


def convert_record(
    record: Mapping[str, Any], columns: Iterable[Mapping[str, Any]], known: Iterable[str] = ()
) -> dict[str, Any]:
    """Return one source record as a landing row. A field outside `known` stops the run."""
    names = set(known)
    if names and (new := sorted(set(record) - names)):
        raise ValueProblem(f"field `{new[0]}` is in no contract and was not there before")
    return {column["name"]: convert(record.get(column["source"]), column) for column in columns}


def _string(value: Any, column: Mapping[str, Any]) -> str:
    if str(column.get("declared")).lower() == "uniqueidentifier":
        return str(value).upper()  # as SQL Server writes it; some drivers give a UUID object
    if isinstance(value, str):
        return value
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    if isinstance(value, bytes | bytearray | memoryview):
        raise ValueProblem("is binary, not text")
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    return str(value)


def _integer(value: Any, column: Mapping[str, Any]) -> int:
    number = Decimal(value.strip()) if isinstance(value, str) else Decimal(value)
    if number != number.to_integral_value():
        raise ValueProblem("is no whole number")
    if not -(2**63) <= number < 2**63:
        raise ValueProblem("is out of range")
    return int(number)


def _number(value: Any, column: Mapping[str, Any]) -> Decimal:
    if isinstance(value, bool):
        raise ValueError
    # `repr` of a float is the shortest text that gives the same float.
    exact = Decimal(repr(value) if isinstance(value, float) else value)
    if not exact.is_finite():
        raise ValueError
    scale, precision = int(column["scale"]), int(column["precision"])
    result = exact.quantize(Decimal(1).scaleb(-scale), context=EXACT)
    # Dust of a float may go. Anything else would lose money in silence.
    dust = column.get("rounds") or (isinstance(value, float) and _is_dust(value, result, column))
    if result != exact and not dust:
        raise ValueProblem(f"has more than {scale} decimals")
    if result.adjusted() >= precision - scale and result != 0:
        raise ValueProblem(f"is out of range for {precision} digits with {scale} decimals")
    return result


def _is_dust(value: float, result: Decimal, column: Mapping[str, Any]) -> bool:
    """Tell whether rounding a float only took away what the float itself is wrong about."""
    if abs(Decimal(value) - result) <= abs(Decimal(value)) * Decimal(2) ** -50:
        return True
    if str(column.get("declared")).lower() != "real":
        return False
    try:
        short = struct.unpack("f", struct.pack("f", float(result)))[0]
    except OverflowError:
        return False
    return bool(short == value)  # a `real` column has only 7 digits


def _boolean(value: Any, column: Mapping[str, Any]) -> bool:
    if isinstance(value, bool):
        return value
    return BOOLEANS[str(value).strip().lower()] if str(value).strip().lower() in BOOLEANS else _no()


def _no() -> bool:
    raise ValueError


def _date(value: Any, column: Mapping[str, Any]) -> dt.date:
    if isinstance(value, dt.datetime) or (isinstance(value, str) and len(value.strip()) > 10):
        moment = _timestamp(value, column)
        if moment.time() != dt.time():
            raise ValueProblem("has a time of day but is a date")
        return moment.date()
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(value.strip())


def _timestamp(value: Any, column: Mapping[str, Any]) -> dt.datetime:
    """Move a time with an offset to UTC. Without one it stays as it is: staging knows the zone.

    Both kinds in one column would be hours apart, so the type in the contract decides.
    """
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value.strip())
    elif not isinstance(value, dt.datetime):
        value = dt.datetime(value.year, value.month, value.day)
    zoned = column.get("zoned") if column["kind"] == "timestamp" else None
    if zoned is not None and zoned != (value.tzinfo is not None):
        raise ValueProblem("has no offset" if zoned else "has an offset, against the contract")
    if value.tzinfo is not None:
        value = value.astimezone(dt.UTC)
    # A plain datetime: some libraries return a subclass of their own.
    return dt.datetime.combine(dt.date(value.year, value.month, value.day), value.time())


def _time(value: Any, column: Mapping[str, Any]) -> dt.time:
    return value if isinstance(value, dt.time) else dt.time.fromisoformat(value.strip())


CONVERTERS = {
    "string": _string,
    "integer": _integer,
    "number": _number,
    "boolean": _boolean,
    "date": _date,
    "timestamp": _timestamp,
    "time": _time,
}
